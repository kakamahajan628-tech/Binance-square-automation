from .db_actor import run_db
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import asyncio
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import httpx
from .models import Snapshot, uid, utc, digest
from .store import Store
from .providers import Transport, BinanceProvider, CoinbaseProvider, ProviderPool, ProviderError
from .analysis import studies, changes, regime, events, setup
from .content import ContentEngine
from .ai_router import AIRouter, AI_JOB
from .campaigns import CampaignManager
from .analytics import Analytics
from .scheduler import Scheduler
from .publisher import PublicationService
from .telegram import Telegram, rejection_message
from .compliance import PUBLICATION_STATES
from .tracking import record_setup, advance
from . import images
from .media import MediaError, persist_png, prepared_image_url
from .image_diagnostics import ImageFailure, failure_code, outcome
from .chart_worker import RenderWork
from .derivatives import BinanceDerivatives
from .news import NewsMonitor
from .neon_runtime import MarketCache

class Desk:

    def __init__(self, settings, store=None, client=None):
        settings.validate()
        self.s = settings
        for name in ('httpx', 'httpcore'):
            logging.getLogger(name).disabled = True
        self.db = store or Store(settings.database)
        self.owned_client = client is None
        self.client = client or httpx.AsyncClient(timeout=20, follow_redirects=False, limits=httpx.Limits(max_connections=10, max_keepalive_connections=5))
        from .bandwidth import request_hook
        if hasattr(self.client, 'event_hooks') and request_hook not in self.client.event_hooks.get('request', []):
            self.client.event_hooks.setdefault('request', []).append(request_hook)
        self.transport = Transport(self.client)
        types = {'binance': BinanceProvider, 'coinbase': CoinbaseProvider}
        self.batch_seconds = settings.neon_batch_seconds if self.db.postgres else 0
        self.market_cache = MarketCache() if self.batch_seconds else None
        self.pool = ProviderPool([types[p](self.transport) for p in settings.providers], self.market_cache or self.db, settings.candle_max_age)
        self.derivatives = BinanceDerivatives(self.transport, self.db) if settings.enable_derivatives else None
        self.news = NewsMonitor(settings, self.db, self.client)
        router = AIRouter(settings, self.db, self.client)
        ai = router if router.configured else None
        self.content = ContentEngine(settings, self.db, ai)
        self.campaigns = CampaignManager(settings, self.db, self.content)
        self.analytics = Analytics(settings, self.db)
        self.scheduler = Scheduler(settings, self.db, self.content.checker)
        self.publisher = PublicationService(settings, self.db, self.content.checker, self.client)
        self.publisher.adapter.recover_image = self.recover_missing_chart
        self.telegram = Telegram(settings, self.db, self, self.client)
        from .manual_posts import ManualPosts, ManualAwarePolicy
        self.manual = ManualPosts(self)
        self.publisher.policy = ManualAwarePolicy(settings, self.db, self.manual)
        self.scan_lock = asyncio.Lock()
        self.signal_draft_lock = asyncio.Lock()
        self.image_render_lock = asyncio.Lock()
        self.image_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='square-chart')
        self.image_render_future = None
        self.image_observations = {}
        self.image_upload_task = None
        self.universe = list(settings.symbols)
        self.universe_checked_at = 0
        self.scan_cursor = 0
        self.universe_state = 'watchlist'
        self.owner = uid()
        from .retention import CleanupWorker
        self.cleanup = CleanupWorker(self.db, self.s.artifacts, self.owner)
        self.task = None
        self.heartbeat_task = None
        self.market_task = None
        self.telegram_task = None
        self.scan_task = None
        self.background_scans = False
        self.scan_last_error = ''
        self.scan_observations = {}
        self.independent_control = False
        self.pulse_task = None
        self.recovery_attempts = 0
        self.idle_until = 0
        self.stopping = False
        self.lease_owned = False
        from .runtime_status import RuntimeStatus
        self.runtime_status = RuntimeStatus(self)
        self.seen_switches = getattr(self.db.conn, 'switches', 0)
        read_runtime = lambda: self.db.state('runtime_settings', {})
        startup_read = getattr(self.db.conn, 'startup_read', None)
        runtime_settings = startup_read(read_runtime, phase='runtime_settings') if startup_read else read_runtime()
        for key, value in runtime_settings.items():
            if key in ('daily_target', 'hourly_cap', 'gap_seconds', 'mode', 'ai_auto_publish'):
                setattr(settings, key, value)
        if settings.require_post_image:
            settings.image_daily_cap = min(100, max(settings.daily_target + 16, settings.daily_target * 3))

    def status(self):
        now = utc()
        last = self.db.state('last_scan')
        return {'paper_mode': self.s.paper_mode, 'publication_mode': self.s.mode, 'live_adapter_enabled': self.s.live_enabled, 'paused': self.db.state('paused', False), 'emergency_stop': self.db.state('emergency_stop', False), 'publisher_blocked': self.db.state('publisher_blocked', False), 'publication': self.publisher.status(), 'scheduler': ('running' if self.lease_owned else 'batch_idle' if self.idle_until > now else 'waiting_for_worker_lease') if self.task and (not self.task.done()) else 'stopped', 'neon_batch_seconds': self.batch_seconds, 'next_database_batch': self.idle_until or None, 'database_storage': self.db.state('storage_usage', {}), 'last_scan': last, 'data_fresh': bool(last and now - last <= self.s.scan_seconds * 2), 'scan_running': bool(self.scan_task and (not self.scan_task.done())), 'scan_last_error': self.scan_last_error, 'scan': dict(self.scan_observations), 'queue_size': min(10000, self.db.count('draft', ['queued', 'approved', 'review', 'chart_rendering', 'uploading_image'])), 'cleanup': {**self.cleanup.status(), 'last_run': self.db.state('master_cleanup', {})}, 'last_publication': self.db.state('last_publication'), 'images': {'automatic_charts': self.s.auto_images, 'daily_cap': self.s.image_daily_cap, 'retention_days': self.s.image_retention_days, 'upload_adapter': 'official_square', 'durable_png_storage': False, 'image_storage': 'disk_and_hash', 'database_image_bytes': False, 'exact_chart_recovery': True, 'required_for_posts': self.s.require_post_image, 'illustration_target_percent': self.s.illustration_share_percent, 'editorial_rotation': self.s.editorial_rotation, 'render_workers': 1, 'upload_workers': 1, 'queue_limit': self.s.image_queue_limit, 'upload_active': bool(self.image_upload_task and (not self.image_upload_task.done())), 'ai_illustrations_enabled': False, 'ai_illustrations_configured': False, 'ai_illustrations_daily_cap': self.s.ai_image_daily_cap}, 'manual_posts': self.manual.status(), 'telegram': 'configured' if self.s.telegram_token else 'disabled', 'database': 'ok' if self.db.state('schema_version') == 1 else 'unknown', 'providers': {p: self.db.state('provider:' + p, {'status': 'not_checked'}) for p in self.s.providers}, 'error_count_recent': sum((r['category'] == 'ERROR' for r in self.db.logs(100))), 'missing_integrations': ['on_chain', 'liquidation_feed', 'automatic_account_metrics'], 'derivatives': 'enabled' if self.derivatives else 'disabled', 'market_universe': {'mode': self.s.market_universe, 'status': self.universe_state, 'selected_count': len(self.universe), 'symbols': self.universe, 'scan_batch_size': self.s.scan_batch_size}, 'ai': {**(self.content.ai.status() if isinstance(self.content.ai, AIRouter) else {}), 'configured': self.content.ai is not None, 'model': self.s.ai_model, 'automatic_validated_posts': self.s.mode == 'automatic' and self.s.ai_auto_publish, 'last_generation': self.db.state('last_ai_generation', {})}}

    async def refresh_universe(self):
        if self.s.market_universe == 'watchlist':
            self.universe = list(self.s.symbols)
            return
        if utc() - self.universe_checked_at < 3600:
            return
        self.universe_checked_at = utc()
        for provider in self.pool.providers:
            if not hasattr(provider, 'liquid_symbols'):
                continue
            try:
                self.universe = await provider.liquid_symbols(self.s.universe_limit, max(1000000, self.s.min_quote_volume))

                def _db_work_1():
                    self.universe_state = 'discovered'
                    self.db.set('market_universe', {'symbols': self.universe, 'at': utc(), 'source': provider.name})
                    return ('return', None)
                    return (None, None)
                _db_control, _db_result = await run_db(self.db, _db_work_1)
                if _db_control == 'return':
                    return _db_result
            except (ProviderError, ValueError, KeyError, TypeError):
                pass
        self.universe_state = 'discovery_unavailable_using_previous_or_watchlist'

    def scan_symbols(self):
        if self.s.market_universe == 'watchlist':
            return self.universe
        anchors = [symbol for symbol in ('BTC', 'ETH') if symbol in self.universe]
        others = [symbol for symbol in self.universe if symbol not in anchors]
        size = min(len(others), self.s.scan_batch_size - len(anchors))
        batch = [others[(self.scan_cursor + i) % len(others)] for i in range(size)] if others else []
        if others:
            self.scan_cursor = (self.scan_cursor + size) % len(others)
        return anchors + batch

    def get_draft(self, ident):
        row = self.db.get(ident)
        if row and row['kind'] == 'signal':
            raise ValueError('Paper signal ID is not a draft ID')
        if not row or row['kind'] != 'draft':
            raise ValueError('Unknown draft')
        return row

    def review(self, ident, approve):
        row = self.get_draft(ident)
        if row['status'] not in ('review', 'approved', 'queued'):
            raise ValueError('Draft is immutable after publication or expiry')
        p = row['payload']
        if approve:
            reasons = self.content.checker.check(p)
            duplicate = self.content.checker.duplicate(p, exclude=ident)
            if duplicate:
                reasons.append(duplicate)
            if reasons:
                raise ValueError('; '.join(reasons))
            p['approved_at'] = utc()
        self.db.update(ident, status='approved' if approve else 'rejected', payload=p, clear_due=True)
        self.db.log('CONTENT', 'Administrator approved draft' if approve else 'Administrator rejected draft', ident)

    def edit(self, ident, title, body):
        row = self.get_draft(ident)
        if row['status'] not in ('review', 'approved', 'queued') or len(body) > 20000 or len(title) > 180:
            raise ValueError('Invalid edit or immutable draft')
        p = {**row['payload'], 'title': title, 'body': body, 'approved_at': None, 'human_review_required': True}
        reasons = self.content.checker.check(p)
        if reasons:
            raise ValueError('; '.join(reasons))
        self.db.update(ident, status='review', payload=p, clear_due=True)
        self.db.log('CONTENT', 'Edited draft; approval invalidated', ident)

    async def create_for_symbol(self, symbol, article=False):
        job = AI_JOB.get()
        if job:
            job['stage'] = 'fresh_market_data'

        async def fetch():
            await self.refresh_universe()
            if symbol not in self.universe and symbol not in self.s.symbols:
                raise ValueError('Symbol must be on configured watchlist')
            current = await self.pool.fetch(symbol)
            current.validate(utc(), self.s.candle_max_age)
            return current
        try:
            snap = await asyncio.wait_for(fetch(), timeout=45)
        except asyncio.TimeoutError:
            raise ValueError('Signal market data timed out') from None
        except ProviderError:
            raise ValueError('Market data unavailable') from None
        if False:
            event = None
        if False:
            m = None

        def _db_work_2():
            nonlocal event, m
            m = studies(snap)
            event = {'symbol': symbol, 'category': 'mover', 'priority': 40, 'angle': 'scenario', 'metrics': m, 'changes': changes(snap), 'as_of': snap.as_of, 'event_key': f"{symbol}:manual:{('article' if article else 'post')}:{int(snap.as_of // 14400)}"}
            self.db.archive_snapshot(snap.dict())
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_2)
        if self.derivatives:
            event = await self.derivatives.for_event(event)
        ident = await self.content.draft(event, article)
        await self.automatic_image_async(ident)
        return ident

    async def create_for_signal(self, ident):
        """Revalidate a paper candidate; create a separate, approval-only draft."""
        async with self.signal_draft_lock:
            if False:
                context_job = None
            if False:
                draft = None
            if False:
                errors = None
            if False:
                now = None
            if False:
                row = None
            if False:
                signal = None
            if False:
                symbol = None

            def _db_work_3():
                nonlocal context_job, draft, errors, now, row, signal, symbol
                row = self.db.get(ident)
                if not row or row['kind'] != 'signal':
                    raise ValueError('Unknown signal')
                signal = row['payload']
                now = utc()
                if row['status'] != 'watching' or signal.get('expires_at', 0) <= now or signal.get('as_of', now + 1) > now:
                    raise ValueError('Signal is inactive or stale; use a fresh signal')
                for draft in self.db.list('draft', limit=10000):
                    if (draft['payload'].get('event') or {}).get('signal_id') != ident:
                        continue
                    if draft['status'] in ('review', 'approved', 'queued'):
                        errors = self.content.checker.check(draft['payload'])
                        if not errors and (draft['payload'].get('event') or {}).get('manual_signal_review'):
                            return ('return', draft['id'])
                    if draft['status'] in PUBLICATION_STATES:
                        raise ValueError('Same underlying event already covered')
                if not self.content.ai:
                    raise ValueError('Signal analysis requires a configured AI endpoint')
                symbol = signal['symbol']
                context_job = AI_JOB.get()
                if context_job:
                    context_job['stage'] = 'fresh_signal_market_data'
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_3)
            if _db_control == 'return':
                return _db_result

            async def fresh_snapshots():
                snapshots = {}
                for asset in dict.fromkeys((symbol, 'BTC', 'ETH')):
                    snap = await self.pool.fetch(asset)
                    snap.validate(utc(), self.s.candle_max_age)
                    if snap.symbol != asset:
                        raise ValueError('Signal market evidence does not match')
                    snapshots[asset] = snap
                return snapshots
            try:
                snapshots = await asyncio.wait_for(fresh_snapshots(), timeout=45)
            except asyncio.TimeoutError:
                raise ValueError('Signal market data timed out') from None
            except ProviderError:
                raise ValueError('Market data unavailable') from None
            if False:
                asset = None
            if False:
                context = None
            if False:
                event = None
            if False:
                fresh = None
            if False:
                key = None
            if False:
                market = None
            if False:
                r = None
            if False:
                rows = None
            if False:
                s = None
            if False:
                snap = None

            def _db_work_4():
                nonlocal asset, context, event, fresh, key, market, r, rows, s, snap
                if context_job:
                    context_job['stage'] = 'signal_setup_revalidation'
                snap = snapshots[symbol]
                if snap.source != signal['source'] or snap.quote != signal['quote']:
                    raise ValueError('Signal market evidence does not match')
                advance(self.db, snap, self.s)
                if self.db.get(ident)['status'] != 'watching':
                    raise ValueError('Signal is inactive or stale; use a fresh signal')
                rows = [{'symbol': asset, 'metrics': studies(s), 'changes': changes(s)} for asset, s in snapshots.items()]
                context = regime(rows)
                market = next((r for r in rows if r['symbol'] == symbol))
                fresh = setup(market, context, self.s)
                if not fresh or fresh['direction'] != signal['direction'] or fresh['type'] != signal['type']:
                    raise ValueError('Signal setup no longer qualifies on fresh evidence')
                event = {'symbol': symbol, 'category': 'setup', 'priority': 85, 'angle': 'risk', 'metrics': {**market['metrics'], **{key: fresh[key] for key in ('entry', 'stop', 'target1', 'target2', 'confidence', 'risk_reward')}}, 'changes': market['changes'], 'direction': fresh['direction'], 'as_of': snap.as_of, 'signal_id': ident, 'manual_signal_review': True, 'signal_expires_at': signal['expires_at'], 'original_signal_as_of': signal['as_of'], 'setup_type': fresh['type'], 'setup_regime': context['name'], 'event_key': f'{symbol}:signal_review:{ident}:{int(snap.as_of)}'}
                self.db.archive_snapshot(snap.dict())
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_4)
            return await self.content.draft(event)

    def image_status(self, *, full=False):
        """Default is safe on the independent control thread: no database IO."""
        from .runtime_status import REVISION
        day = datetime.now(ZoneInfo(self.s.timezone)).date().isoformat()
        observed = dict(self.image_observations)
        report = {'implementation_revision': REVISION, 'status_source': 'memory_observations', 'automatic_charts': self.s.auto_images, 'day': day, 'timezone': self.s.timezone, 'daily_cap': self.s.image_daily_cap, 'budget_counts': 'Generated/reserved charts; terminal unpublished v27 reservations are refunded, attempts stay capped.' if self.s.require_post_image else 'Generated/reserved charts, including unpublished drafts; not published image posts.', 'render_busy': bool(self.image_render_lock.locked() or (self.image_render_future and (not self.image_render_future.done()))), 'upload_active': bool(self.image_upload_task and (not self.image_upload_task.done())), 'render_timeout_seconds': self.s.image_render_timeout_seconds, 'illustration_target_percent': self.s.illustration_share_percent, 'upload_request_timeout_seconds': self.s.image_upload_timeout_seconds, 'upload_recovery_window_seconds': 180, 'queue_limit': self.s.image_queue_limit, **observed, 'details': '/image_status full reads current budget and last saved outcome from the database.'}
        if observed.get('budget', {}).get('day') != day:
            report['budget'] = {'day': day, 'used_or_reserved': None, 'observed_at': None}
        if full:
            report['status_source'] = 'database_and_memory'
            report['budget'] = {'day': day, 'used_or_reserved': self.db.budget_used(day, 'images'), 'observed_at': utc()}
            self.image_observations = {**self.image_observations, 'budget': report['budget']}
            report['last_saved_outcome'] = self.db.state('image_last_outcome', {})
            report['upload_retry_after'] = self.db.state('image_retry_after', 0)
            if self.s.illustration_share_percent:
                from .visual_art import statistics
                report['visual_mix'] = statistics(self.db,day,self.s.timezone)
            report['rendering_drafts'] = self.db.count('draft', ['chart_rendering'])
            report['uploading_drafts'] = self.db.count('draft', ['uploading_image'])
        return report

    def record_image_outcome(self, ident, code, stage, started, *, budget_refunded=False, render_timing=None):
        item = outcome(ident, code, stage, started, budget_refunded=budget_refunded)
        values = {**self.image_observations, 'last_attempt': item}
        if code == 'attached':
            values['last_attachment'] = item
        elif code in ('upload_prepared', 'upload_pending'):
            values['last_upload'] = item
        else:
            values['last_failure'] = item
        if render_timing is not None:
            values['last_render_timing'] = {'draft_id': item['draft_id'], **render_timing}
        self.image_observations = values
        saved = {**item, **({'render_timing': render_timing} if render_timing is not None else {})}
        logger = logging.getLogger('square_desk')
        (logger.info if code in ('attached', 'upload_prepared', 'upload_pending') else logger.warning)('IMAGE_RESULT %s', json.dumps(saved, separators=(',', ':')))
        try:
            with self.db.transaction():
                self.db.set('image_last_outcome', saved)
                if code not in ('attached', 'upload_prepared', 'upload_pending'):
                    self.db.log('IMAGE', 'Chart outcome: ' + json.dumps(saved, separators=(',', ':')), item['draft_id'])
        except Exception as error:
            logging.getLogger('square_desk').warning('IMAGE_DIAGNOSTIC_UNSAVED type=%s', type(error).__name__)

    def recover_failed_image(self, plan, filename):
        if plan is None:
            return False
        try:
            with self.db.transaction():
                lease = self.db.state('worker_lease', {})
                owns = self.publisher.worker_owner is None or (lease.get('owner') == self.publisher.worker_owner and lease.get('until', 0) > utc())
                current = self.db.get(plan['id'])
                if not owns or not current:
                    return False
                if filename and current['payload'].get('image') == filename:
                    return False
                if current['status'] == 'chart_rendering':
                    self.db.update(plan['id'], status=plan['row']['status'], payload=plan['row']['payload'], clear_due=True)
                self.db.conn.execute('UPDATE budgets SET used=CASE WHEN used>=? THEN used-? ELSE 0 END WHERE day=? AND category=?', (1, 1, plan['day'], 'images'))
            return True
        except Exception as error:
            logging.getLogger('square_desk').warning('IMAGE_RECOVERY_UNCONFIRMED type=%s', type(error).__name__)
            return False

    def make_image(self, ident, *, automatic=False):
        plan, filename, stage, started = (None, None, 'planning', time.monotonic())
        try:
            if self.image_render_lock.locked() or (self.image_render_future and (not self.image_render_future.done())):
                raise ImageFailure('renderer_busy', 'Image renderer busy; text posting remains available')
            plan = self.image_plan(ident, automatic)
            stage = 'rendering'
            filename = self.render_image(plan)
            stage = 'attaching'
            result = self.attach_rendered_image(plan, filename)
        except BaseException as error:
            refunded = self.recover_failed_image(plan, filename)
            self.record_image_outcome(ident, failure_code(error, stage), stage, started, budget_refunded=refunded)
            raise
        self.record_image_outcome(ident, 'attached', 'attached', started)
        return result

    def image_plan(self, ident, automatic):
        row = self.get_draft(ident)
        if row['status'] not in ('review', 'approved', 'queued'):
            raise ImageFailure('immutable', 'Cannot change published media')
        p = dict(row['payload'])
        event = p.get('event')
        pending = [r for r in self.db.list('draft', ['approved', 'queued', 'chart_rendering', 'uploading_image']) if r['id'] != ident and r['payload'].get('image') and (not prepared_image_url(r['payload'], self.s.square_key))]
        if len(pending) >= self.s.image_queue_limit:
            raise ImageFailure('queue_full', 'Image queue full; text posting remains available')
        if automatic and (not (self.s.auto_images and self.s.mode == 'automatic' and self.s.ai_auto_publish and (row['status'] == 'approved') and (p.get('generated_by') in ('ai', 'auto_breaking_news') or p.get('category') in ('education', 'news')) and (p.get('risk') != 'high' and not p.get('human_review_required') or p.get('approved_at')) and (event or p.get('category') in ('education', 'news')) and (not p.get('campaign_id')))):
            raise ImageFailure('ineligible', 'Automatic chart requires an eligible AI draft')
        day = datetime.now(ZoneInfo(self.s.timezone)).date().isoformat()
        if event:
            if utc() - event['as_of'] > self.s.draft_max_age:
                raise ImageFailure('evidence_expired', 'Chart evidence expired')
            from .chart_restore import snapshot_row
            snapshot_id = digest([event['metrics']['source'], event['symbol'], 900, event['as_of']])
            archived = snapshot_row(self.db, snapshot_id)
            if not archived:
                data = self.db.state(f"cache:{event['symbol']}:900")
                if not data or data['source'] != event['metrics']['source'] or data['candles'][-1]['end'] != event['as_of']:
                    raise ImageFailure('evidence_missing', 'Exact chart evidence unavailable; regenerate draft')
                from .store import Repository
                with self.db.transaction():
                    Repository.archive_snapshot(self.db, data)
                archived = snapshot_row(self.db, snapshot_id)
            data = archived['payload'] if archived else None
            if not data:
                raise ImageFailure('evidence_missing', 'Exact chart evidence unavailable; regenerate draft')
        from .chart_alignment import for_draft
        context = for_draft(p) if event else None
        if event:
            from .visual_design import FONT_PACK
            if p.get('editorial_concept'):
                from .institutional_views import enrich
                context = enrich(self.db, p, context, self.s)
            else:
                # Rotate across all 10 layman-friendly Pro Chart & Visual Diagram formats
                # even when DESK_EDITORIAL_ROTATION=false.
                v32_pool = (3, 19, 10, 16, 7, 1, 8, 15, 2, 11)
                seed_val = int(digest([day, ident, event.get('symbol', ''), event.get('as_of', 0)])[:8], 16)
                engine_id = v32_pool[seed_val % len(v32_pool)]
                context.update(
                    engine=engine_id,
                    palette=1,
                    changes=event.get('changes', {}),
                )
                if p.get('content_style') == 'multi_coin':
                    from .content_mix import valid_provenance
                    if valid_provenance(p):
                        m = event['metrics']
                        as_of = event['as_of']
                        primary = snapshot_row(self.db, digest([m['source'], event['symbol'], 900, as_of]))
                        if primary:
                            ends = [x['end'] for x in primary['payload']['candles'][-48:]]
                            curves = []
                            for peer in p['internal_evidence'].get('related', [])[:2]:
                                peer_row = snapshot_row(self.db, digest([m['source'], peer['symbol'], 900, as_of]))
                                if not peer_row:
                                    continue
                                try:
                                    from .models import Snapshot
                                    snap = Snapshot.read(peer_row['payload'])
                                    snap.validate(as_of + 1, self.s.candle_max_age)
                                except (KeyError, ValueError, TypeError):
                                    continue
                                if snap.source != m['source'] or snap.quote != m['quote'] or snap.interval != 900:
                                    continue
                                if [x.end for x in snap.candles[-48:]] != ends:
                                    continue
                                closes = [x.close for x in snap.candles[-48:]]
                                curves.append({'symbol': snap.symbol, 'indexed': [x / closes[0] * 100 for x in closes], 'snapshot_digest': digest(peer_row['payload'])})
                            if len(curves) == 2:
                                context['peer_curves'] = curves
            context.update(renderer='institutional-v32-1', font_pack=FONT_PACK)
        if automatic and event and self.s.illustration_share_percent:
            from .visual_art import choose
            context = choose(self.s,self.db,p,ident,day,context)
        elif event and p.get('visual_mix'):
            # A manual redraw chooses the data renderer; do not leave a stale
            # illustration label/quota marker attached to the resulting chart.
            p['visual_mix'] = {**p['visual_mix'],'kind':'chart'}
            p['visual_mix'].pop('asset_id',None)
        from .editorial_cards_v32 import recipe as card_recipe
        prepared_card = card_recipe(p) if not event else None
        if self.s.require_post_image:
            from .image_budget import release_terminal
            release_terminal(self.db)
        attempt_cap = max(60, 6 * self.s.daily_target)
        if self.s.require_post_image and self.db.budget_used(day, 'image_attempts') >= attempt_cap:
            raise ImageFailure('budget_exhausted', 'Image attempt safety cap reached')
        if not self.db.reserve_budget(day, 'images', 1, self.s.image_daily_cap):
            raise ImageFailure('budget_exhausted', 'Image budget exhausted')
        if self.s.require_post_image:
            self.db.reserve_budget(day, 'image_attempts', 1, attempt_cap)
        from .chart_alignment import for_draft
        return {'id': ident, 'payload': p, 'row': row, 'data': data if event else None, 'context': context,
                'day': day, 'automatic': automatic, 'approval_binding':digest(row['payload']),
                'card_recipe':prepared_card}

    def render_image(self, plan):
        p = plan['payload']
        event = p.get('event')
        from .chart_alignment import for_draft
        if event:
            return images.chart(Snapshot.read(plan['data']), event['metrics'], self.s.artifacts, context=plan.get('context') or for_draft(p))
        from .editorial_cards_v32 import recipe,render
        return render(plan.get('card_recipe') or recipe(p),self.s.artifacts)

    def attach_rendered_image(self, plan, filename):
        p, ident = (plan['payload'], plan['id'])
        with self.db.transaction():
            if self.publisher.worker_owner is not None:
                lease = self.db.state('worker_lease', {})
                if lease.get('owner') != self.publisher.worker_owner or lease.get('until', 0) <= utc():
                    raise ImageFailure('worker_lease_lost', 'Image preparation lost worker lease')
            current = self.db.get(ident)
            if not current or current['status'] not in ('review', 'approved', 'queued', 'chart_rendering'):
                raise ImageFailure('immutable', 'Cannot change published media')
            if digest(current['payload']) != plan.get('approval_binding',digest(plan['row']['payload'])):
                raise ImageFailure('draft_changed', 'Draft changed while the image was rendering')
            approved_before = (plan['row']['status'] in ('approved','queued') and bool(current['payload'].get('approved_at')))
            previous_image = current['payload'].get('image')
            previous_hash = current['payload'].get('image_hash')
            event = p.get('event')
            if event and utc() - event['as_of'] > self.s.draft_max_age:
                raise ImageFailure('evidence_expired', 'Chart evidence expired')
            p['image_hash'] = persist_png(self.db, self.s.artifacts, filename)
            p['image'] = filename
            same_approved_image = approved_before and filename == previous_image and p['image_hash'] == previous_hash
            if same_approved_image:
                self.db.conn.execute('UPDATE budgets SET used=CASE WHEN used>0 THEN used-1 ELSE 0 END WHERE day=? AND category=?',(plan['day'],'images'))
            if self.s.require_post_image and not same_approved_image:
                p['image_reservation'] = {'day': plan['day'], 'released': False}
            if event:
                from .chart_restore import recipe
                p['image_recipe'] = recipe(plan)
            elif p.get('category') in ('education','news', 'campaign', 'scenario_audit'):
                from .editorial_cards_v32 import recipe
                p['image_recipe'] = plan.get('card_recipe') or recipe(p)
            if not same_approved_image:
                p.pop('image_upload', None)
                p.pop('image_pending', None)
            automatic = plan['automatic'] and self.s.auto_images and (self.s.mode == 'automatic') and self.s.ai_auto_publish
            if not automatic and not same_approved_image:
                p['approved_at'], p['human_review_required'] = (None, True)
            self.db.update(ident, payload=p, status='approved' if automatic or same_approved_image else 'review', clear_due=True)
            art = p.get('visual_mix',{}).get('kind') == 'illustration'
            self.db.log('IMAGE', ('Editorial illustration attached' if art else 'Grounded chart attached by explicit automatic-image setting') if automatic else 'Validated raster saved; media change requires approval', ident)
        return filename

    async def recover_missing_chart(self, draft):
        from .chart_restore import plan, render
        from .manual_media import save_png
        if self.stopping or self.image_render_lock.locked() or (self.image_render_future and (not self.image_render_future.done())):
            raise MediaError('media_recovery_busy')
        async with self.image_render_lock:
            replay = await run_db(self.db, lambda: plan(self.db, draft, self.s.draft_max_age))
            work = RenderWork(render, replay, self.s.image_render_timeout_seconds)
            self.image_render_future = self.image_executor.submit(work)
            try:
                data = await work.wait(self.image_render_future)
            except asyncio.TimeoutError:
                raise MediaError('media_timeout') from None
            except (ValueError, OSError):
                raise MediaError('media_recovery_unavailable') from None
            if self.stopping or not 0 <= utc() - replay['as_of'] <= self.s.draft_max_age:
                raise MediaError('media_recovery_unavailable')
            filename = save_png(self.s.artifacts, data)
            if filename != draft['image']:
                raise MediaError('media_changed')

    async def make_image_async(self, ident, *, automatic=False):
        plan, filename, stage, started = (None, None, 'planning', time.monotonic())
        work = None
        try:
            if self.stopping or self.image_render_lock.locked() or (self.image_render_future and (not self.image_render_future.done())):
                raise ImageFailure('renderer_busy', 'Image renderer busy; text posting remains available')
            async with self.image_render_lock:
                if False:
                    plan = None
                if False:
                    stage = None
                if False:
                    work = None

                def _db_work_5():
                    nonlocal plan, stage, work
                    plan = self.image_plan(ident, automatic)
                    stage = 'claiming'
                    self.db.update(ident, status='chart_rendering', clear_due=True)
                    stage = 'rendering'
                    work = RenderWork(self.render_image, plan, self.s.image_render_timeout_seconds)
                    self.image_render_future = self.image_executor.submit(work)
                    return (None, None)
                _db_control, _db_result = await run_db(self.db, _db_work_5)
                filename = await work.wait(self.image_render_future)
                stage = 'attaching'
                result = await run_db(self.db, lambda: self.attach_rendered_image(plan, filename))
        except BaseException as error:
            refunded = await run_db(self.db, lambda: self.recover_failed_image(plan, filename))
            await run_db(self.db, lambda: self.record_image_outcome(ident, failure_code(error, stage), stage, started, budget_refunded=refunded, render_timing=work.timings() if work is not None else None))
            raise
        await run_db(self.db, lambda: self.record_image_outcome(ident, 'attached', 'attached', started, render_timing=work.timings()))
        return result

    def automatic_image(self, ident):
        if not self.s.auto_images:
            return
        row = self.db.get(ident)
        p = row['payload']
        if row['status'] != 'approved' or (p.get('generated_by') not in ('ai', 'auto_breaking_news') and p.get('category') not in ('education', 'news')) or ((p.get('risk') == 'high' or p.get('human_review_required')) and not p.get('approved_at')):
            return
        try:
            self.make_image(ident, automatic=True)
        except (ValueError, OSError, MediaError):
            pass

    async def automatic_image_async(self, ident):
        if False:
            p = None
        if False:
            row = None

        def _db_work_6():
            nonlocal p, row
            if not self.s.auto_images:
                return ('return', None)
            row = self.db.get(ident)
            p = row['payload']
            if row['status'] != 'approved' or (p.get('generated_by') not in ('ai', 'auto_breaking_news') and p.get('category') not in ('education', 'news')) or ((p.get('risk') == 'high' or p.get('human_review_required')) and not p.get('approved_at')):
                return ('return', None)
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_6)
        if _db_control == 'return':
            return _db_result
        try:
            await self.make_image_async(ident, automatic=True)
        except (ValueError, OSError, MediaError, asyncio.TimeoutError):
            pass

    async def prepare_missing_images(self):
        """One bounded local retry per cycle; never change an approved image."""
        if not self.s.require_post_image or self.stopping or self.image_render_lock.locked():
            return
        def pending():
            if (self.db.state('paused',False) or self.db.state('emergency_stop',False)
                    or self.db.state('publisher_blocked',False)):
                return []
            return [r for r in self.db.list('draft',['approved'],limit=100)
                if not r['payload'].get('image') and not r['payload'].get('submitted_at')
                and not self.content.checker.check(r['payload'])
                and (not r['payload'].get('event') or 0 <= utc()-r['payload']['event']['as_of'] <= self.s.draft_max_age)]
        rows=await run_db(self.db,pending)
        attempts=getattr(self,'_missing_image_attempts',{})
        alive={r['id'] for r in rows}
        self._missing_image_attempts={k:v for k,v in attempts.items() if k in alive}
        for row in rows:
            count,after=self._missing_image_attempts.get(row['id'],(0,0))
            if count>=3 or utc()<after:continue
            self._missing_image_attempts[row['id']]=(count+1,utc()+60)
            await self.automatic_image_async(row['id'])
            break

    def start_image_upload(self):
        if self.image_upload_task and (not self.image_upload_task.done()):
            return
        if self.stopping or self.s.paper_mode or (not self.s.live_enabled):
            return
        if self.s.require_post_image:
            from .image_budget import release_terminal
            release_terminal(self.db)
        rows = [row for row in self.db.list('draft', ['approved', 'queued']) if row['payload'].get('image')]
        if not rows:
            return
        if self.db.state('paused', False) or self.db.state('emergency_stop', False) or self.db.state('publisher_blocked', False) or (utc() < self.db.state('image_retry_after', 0)):
            return
        rows.sort(key=lambda r: (-r['payload']['priority'], r['created']))
        for row in rows:
            p = row['payload']
            if not p.get('image') or prepared_image_url(p, self.s.square_key):
                continue
            pending = p.get('image_pending')
            retry = pending.get('next_check_at', 0) if isinstance(pending, dict) else 0
            if type(retry) in (int, float) and 0 < retry - utc() <= 180:
                continue
            gate = self.publisher.policy.gate(row)
            if self.content.checker.check(p) or self.publisher.policy.live_gate() or gate not in (None, 'Minimum spacing conflict'):
                continue
            if (p.get('risk') == 'high' or p.get('human_review_required') or self.s.mode == 'approval') and (not p.get('approved_at')):
                continue
            self.db.update(row['id'], status='uploading_image', clear_due=True)
            self.image_upload_task = asyncio.create_task(self.upload_image_background(row['id']))
            return

    async def upload_image_background(self, ident):
        started = time.monotonic()
        try:
            await self.publisher.prepare_image_job(ident)
            if False:
                pending = None
            if False:
                ready = None
            if False:
                row = None

            def _db_work_7():
                nonlocal pending, ready, row
                row = self.db.get(ident)
                ready = row and prepared_image_url(row['payload'], self.s.square_key)
                pending = row and row['status'] == 'approved' and row['payload'].get('image_pending')
                self.record_image_outcome(ident, 'upload_prepared' if ready else 'upload_pending' if pending else 'upload_not_prepared', 'processing' if pending else 'upload', started)
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_7)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if False:
                lease = None
            if False:
                owns = None
            if False:
                p = None
            if False:
                row = None

            def _db_work_8():
                nonlocal lease, owns, p, row
                with self.db.transaction():
                    lease = self.db.state('worker_lease', {})
                    owns = self.publisher.worker_owner is None or (lease.get('owner') == self.publisher.worker_owner and lease.get('until', 0) > utc())
                    if not owns:
                        return ('return', None)
                    self.db.log('IMAGE', 'Background upload unavailable: ' + type(error).__name__, ident)
                    row = self.db.get(ident)
                    if row and row['status'] == 'uploading_image':
                        p = row['payload']
                        p.update(approved_at=None, human_review_required=True)
                        self.db.update(ident, status='review', payload=p, clear_due=True)
                self.record_image_outcome(ident, 'upload_failed', 'upload', started)
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_8)
            if _db_control == 'return':
                return _db_result

    async def stop_image_upload(self):
        if self.image_upload_task:
            self.image_upload_task.cancel()
            try:
                await self.image_upload_task
            except asyncio.CancelledError:
                pass
            self.image_upload_task = None

    async def scan(self):
        async with self.scan_lock:
            started = time.monotonic()
            self.scan_observations = {'started_at': utc(), 'phase': 'discovery', 'observed': 0, 'unavailable': 0, 'candidates': 0, 'drafts_created': 0}
            await self.refresh_universe()
            if not getattr(self, '_scenario_backfill_done', False):
                def backfill_scenarios():
                    from .scenario_receipts import capture
                    for publication in self.db.list('draft', ['published'], since=utc()-14400, limit=100):
                        capture(self.db, publication)
                await run_db(self.db, backfill_scenarios)
                self._scenario_backfill_done = True
            rows, snapshots = ([], {})
            from .planning import PlanningStore
            tracking_store = PlanningStore(self.db)
            semaphore = asyncio.Semaphore(2)

            async def observe(symbol):
                async with semaphore:
                    try:
                        snap = await self.pool.fetch(symbol)
                        try:
                            slow = await self.pool.fetch(symbol, 3600)
                        except (ProviderError, ValueError):
                            slow = None
                        return (symbol, snap, slow)
                    except (ProviderError, ValueError):
                        return (symbol, None, None)
            selected = self.scan_symbols()
            tasks = [asyncio.create_task(observe(symbol)) for symbol in selected]
            self.scan_observations.update(phase='market_data', requested=len(tasks))
            try:
                for completed in asyncio.as_completed(tasks):
                    symbol, snap, slow = await completed
                    if False:
                        slow = None

                    def _db_work_9():
                        nonlocal slow
                        if snap is None:
                            self.scan_observations['unavailable'] += 1
                            self.db.log('DATA', f'No fresh validated candles for {symbol}')
                            return ('continue', None)
                        if slow and (slow.source != snap.source or slow.quote != snap.quote):
                            slow = None
                        return (None, None)
                    _db_control, _db_result = await run_db(self.db, _db_work_9)
                    if _db_control == 'continue':
                        continue
                    try:
                        if False:
                            row = None

                        def _db_work_10():
                            nonlocal row
                            snap.validate(utc(), self.s.candle_max_age)
                            snapshots[symbol] = snap
                            self.db.archive_snapshot(snap.dict())
                            row = {'symbol': symbol, 'metrics': studies(snap), 'changes': changes(snap, slow)}
                            return (None, None)
                        _db_control, _db_result = await run_db(self.db, _db_work_10)
                        # Fetch optional derivatives only after the draft slot/cap gates.
                        row['derivatives'] = None

                        def _db_work_11():
                            rows.append(row)
                            advance(tracking_store, snap, self.s)
                            self.scan_observations['observed'] += 1
                            return (None, None)
                        _db_control, _db_result = await run_db(self.db, _db_work_11)
                    except (ProviderError, ValueError):
                        self.scan_observations['unavailable'] += 1
                    await asyncio.sleep(0)
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            changed = list(tracking_store.changed.items())
            for offset in range(0, len(changed), 64):
                if False:
                    batch = None
                if False:
                    lease = None

                def _db_work_12():
                    nonlocal batch, lease
                    batch = PlanningStore(self.db)
                    batch.changed = dict(changed[offset:offset + 64])
                    batch.originals = tracking_store.originals
                    with self.db.transaction():
                        lease = self.db.state('worker_lease', {})
                        if self.publisher.worker_owner is not None and (not (lease.get('owner') == self.publisher.worker_owner and lease.get('until', 0) > utc())):
                            raise ValueError('Worker lease lost before tracking persistence')
                        batch.flush()
                    return (None, None)
                _db_control, _db_result = await run_db(self.db, _db_work_12)
                await asyncio.sleep(0)
            if False:
                attempted = None
            if False:
                candidates = None
            if False:
                context = None
            if False:
                created = None
            if False:
                current = None
            if False:
                ident = None
            if False:
                planning = None
            if False:
                previous = None
            if False:
                r = None
            if False:
                row = None
            if False:
                signal = None
            if False:
                weights = None

            def _db_work_13():
                nonlocal attempted, candidates, context, created, current, ident, planning, previous, r, row, signal, weights
                self.scan_observations['phase'] = 'candidate_selection'
                from .scenario_receipts import build_reviews
                for review_id in build_reviews(self.db, self.content.checker):
                    self.telegram.notify('Published scenario review ready: /preview ' + review_id +
                                         '\nReview the outcome; supply media and approve only after checking it.',
                                         key='scenario-review:' + review_id)
                rows.sort(key=lambda row: selected.index(row['symbol']))
                if self.market_cache:
                    self.market_cache.flush(self.db)
                if not rows:
                    self.telegram.notify('Market scan blocked: no fresh validated candles. Numerical publications are withheld.', key=f'data_fail:{int(utc() // 3600)}')
                    self.db.set('latest_market', [])
                    self.scan_observations.update(phase='finished', reason='No fresh validated candles', seconds=round(time.monotonic() - started, 2), finished_at=utc())
                    return ('return', None)
                previous = self.db.state('latest_market', []) if self.s.market_universe == 'top_liquid' else []
                current = {r['symbol']: r for r in previous if r['symbol'] in self.universe and 0 <= utc() - r['metrics']['as_of'] <= self.s.candle_max_age}
                current.update({r['symbol']: r for r in rows})
                self.db.set('latest_market', list(current.values()))
                self.db.set('last_scan', utc())
                context = regime(rows)
                self.db.set('regime', context)
                candidates = []
                for row in rows:
                    signal = setup(row, context, self.s)
                    if signal:
                        signal['derivatives'] = row.get('derivatives')
                        try:
                            ident = record_setup(self.db, signal)
                            self.telegram.notify(f"Paper signal ${signal['symbol']} {signal['direction']}\nHeuristic score {signal['confidence']:.2f}; not probability.\nEntry {signal['entry']:.6g}, stop {signal['stop']:.6g}, target {signal['target1']:.6g} {signal['quote']}\nSignal ID: {ident}\nPaper tracking only; this ID is not a publishable draft.\nDetails: /preview {ident}\nCreate reviewed AI draft: /signal_draft {ident}", key='signal:' + ident)
                        except sqlite3.IntegrityError:
                            from .tracking import setup_fingerprint
                            original=self.db.conn.execute('SELECT id FROM entities WHERE kind=? AND fingerprint=?',('signal',setup_fingerprint(signal))).fetchone()
                            if not original:raise ValueError('Original paper setup link unavailable')
                            ident=original[0]
                        if os.getenv('DESK_AUTO_PUBLISH_SIGNALS', 'false').strip().lower() in ('1', 'true', 'yes', 'on'):
                            candidates.append({'symbol': row['symbol'], 'category': 'setup', 'priority': 85, 'angle': 'risk', 'metrics': {**row['metrics'], 'entry': signal['entry'], 'stop': signal['stop'], 'target1': signal['target1'], 'target2': signal['target2'], 'confidence': signal['confidence'], 'risk_reward': signal['risk_reward']}, 'changes': row['changes'], 'direction': signal['direction'], 'as_of': row['metrics']['as_of'], 'signal_id': ident, 'setup_type':signal['type'],'setup_regime':context['name'], 'event_key': f"{row['symbol']}:setup:{int(row['metrics']['as_of'] // 14400)}"})
                    candidates.extend(events(row, self.s))
                weights = self.db.state('category_weights', {})
                candidates.sort(key=lambda e: -(e['priority'] * weights.get(e['category'], 1)))
                self.scan_observations['candidates'] = len(candidates)
                self.scan_observations['reason'] = 'No qualifying market events' if not candidates else 'Evaluating candidates'
                created = 0
                attempted = 0
                self._scan_review_attempts = 0
                planning = PlanningStore(self.db)
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_13)
            if _db_control == 'return':
                return _db_result
            from .compliance import Compliance
            planning_policy = Compliance(self.s, planning)
            for event in candidates:
                if False:
                    article = None
                if False:
                    articles_today = None
                if False:
                    attempted = None
                if False:
                    event = None
                if False:
                    expected = None
                if False:
                    gap = None
                if False:
                    hour = None
                if False:
                    last_sent = None
                if False:
                    media_pending = None
                if False:
                    pending = None
                if False:
                    published = None
                if False:
                    r = None
                if False:
                    related = None
                if False:
                    start = None
                if False:
                    total_today = None

                def _db_work_14():
                    nonlocal article, articles_today, attempted, event, expected, gap, hour, last_sent, media_pending, pending, published, r, related, start, total_today
                    if attempted >= self.s.max_drafts_per_scan or len(planning.list('draft', ['review', 'approved', 'queued'])) >= 50:
                        self.scan_observations['reason'] = 'Draft attempt or review queue limit reached'
                        return ('break', None)
                    published = planning.list('draft', PUBLICATION_STATES, limit=10000)
                    start, hour = self.publisher.policy.window(utc())
                    total_today = sum((self.publisher.policy.window(r['payload'].get('submitted_at', r['updated']))[0] == start for r in published))
                    pending = len(planning.list('draft', ['approved', 'queued'] if self.s.mode == 'automatic' else ['approved', 'queued', 'review']))
                    if total_today >= planning_policy.caps()['daily'] or pending >= self.s.max_drafts_per_scan:
                        self.scan_observations['reason'] = 'Daily publication cap or pending draft limit reached'
                        return ('break', None)
                    if self.s.mode == 'automatic' and self.s.ai_auto_publish:
                        if hour not in self.s.publishing_hours:
                            self.scan_observations['reason'] = 'Outside publication hours'
                            return ('continue', None)
                        review_event = event['category'] in ('shock', 'setup')
                        if review_event:
                            reviews = [r for r in planning.list('draft', ['review']) if r['payload'].get('category') in ('shock','setup')]
                            if self._scan_review_attempts or len(reviews) >= 2:
                                return ('continue', None)
                        gap = planning_policy.caps()['gap']
                        last_sent = max((r['payload'].get('submitted_at', r['updated']) for r in published), default=0)
                        pending_rows = planning.list('draft', ['approved','queued','chart_rendering','uploading_image'])
                        review_rows = planning.list('draft', ['review'])
                        sym_hold = planning_policy.symbol_hold({'event':event}, published + pending_rows + review_rows, utc())
                        if sym_hold:
                            self.scan_observations['reason'] = sym_hold
                            return ('continue', None)
                        if not review_event:
                            from .editorial_runtime import generation_hold
                            hold = generation_hold(self.s,event,published,pending_rows,utc(),planning_policy.caps()['daily'],gap)
                            if hold:
                                self.scan_observations['reason'] = hold
                                return ('break' if hold in ('Daily publication capacity already reserved','Fresh rolling draft buffer full','Next buffered slot is outside publishing hours','Next publication slot not yet near') else 'continue', None)
                    article = False
                    if self.s.auto_articles and self.s.mode == 'automatic' and self.s.ai_auto_publish and self.content.ai:
                        expected = min(self.s.article_daily_cap, int(hour >= 10) + int(hour >= 18))
                        related = published + planning.list('draft', ['approved', 'queued', 'review'])
                        articles_today = sum((r['payload'].get('article', False) and self.publisher.policy.window(r['payload'].get('submitted_at', r['created']))[0] == start for r in related))
                        article = articles_today < expected
                    if article:
                        event = {**event, 'event_key': event['event_key'] + ':article'}
                    if any((r['status'] not in ('expired', 'rejected') and (r['payload'].get('event') or {}).get('event_key') == event['event_key'] for r in planning.list('draft', since=int(start) - 7 * 86400, limit=10000))):
                        self.scan_observations['reason'] = 'Event already has a draft'
                        return ('continue', None)
                    if self.s.mode == 'automatic' and self.s.ai_auto_publish and event['category'] in ('shock','setup'):
                        self._scan_review_attempts += 1
                    attempted += 1
                    if self.telegram.job_task and (not self.telegram.job_task.done()):
                        self.scan_observations['reason'] = 'Manual generation owns the next AI slot'
                        return ('break', None)
                    return (None, None)
                _db_control, _db_result = await run_db(self.db, _db_work_14)
                if _db_control == 'break':
                    break
                if _db_control == 'continue':
                    continue
                try:
                    if not 0 <= utc() - event['as_of'] <= self.s.candle_max_age:
                        self.scan_observations['reason'] = 'Observation aged before drafting; next scan must refresh it'
                        continue
                    self.scan_observations.update(phase='draft_generation', symbol=event['symbol'])
                    if self.derivatives:
                        event = await self.derivatives.for_event(event)
                    ident = await self.content.draft(event, article=article)
                    await self.automatic_image_async(ident)
                    if await run_db(self.db, lambda: event['category'] in ('volume', 'shock') and (self.s.paper_mode or not self.s.live_enabled) and (not self.db.get(ident)['payload'].get('image'))):
                        try:
                            await self.make_image_async(ident)
                        except (ValueError, OSError, MediaError, asyncio.TimeoutError):

                            def _db_work_15():
                                self.db.log('IMAGE', 'Image omitted: budget, evidence or rendering failure', ident)
                                return (None, None)
                            _db_control, _db_result = await run_db(self.db, _db_work_15)
                    if False:
                        controls = None
                    if False:
                        created = None
                    if False:
                        row = None

                    def _db_work_16():
                        nonlocal controls, created, row, planning, planning_policy
                        row = self.db.get(ident)
                        controls = f'\n\n/approve {ident}\n/reject {ident}' if row['status'] == 'review' else '\nValidated draft approved; awaiting scheduler and publication gates.'
                        if row['payload'].get('image'):
                            controls += ('\nIllustration attached. Dashboard: Preview image.' if row['payload'].get('visual_mix',{}).get('kind') == 'illustration' else '\nChart attached. Dashboard: Preview chart.')
                        self.telegram.notify(f"Draft {ident} [{row['status']}] [{row['payload']['generated_by']}]\n{row['payload']['title']}\n\n{row['payload']['body']}" + controls, key='draft:' + ident)
                        if row['status'] == 'approved' and self.s.mode == 'automatic':
                            self.db.set('last_auto_draft', utc())
                        created += 1
                        # A real draft was committed outside the read-only plan.
                        # Refresh now so the next candidate sees its reservation,
                        # symbol and status instead of the pre-insert cache.
                        planning = PlanningStore(self.db)
                        planning_policy = Compliance(self.s, planning)
                        return (None, None)
                    _db_control, _db_result = await run_db(self.db, _db_work_16)
                except (ValueError, sqlite3.IntegrityError) as error:

                    def _db_work_17():
                        self.db.log('CONTENT', rejection_message(error))
                        self.scan_observations['reason'] = rejection_message(error)
                        return (None, None)
                    _db_control, _db_result = await run_db(self.db, _db_work_17)
                finally:
                    planning = PlanningStore(self.db)
                    planning_policy = Compliance(self.s, planning)
            if False:
                day = None
            if False:
                ident = None

            def _db_work_18():
                nonlocal day, ident
                day = datetime.now(ZoneInfo(self.s.timezone)).date().isoformat()
                if created == 0 and self.content.ai is None and (self.db.state('last_education_day') != day):
                    ident = self.content.education()
                    if ident:
                        self.db.set('last_education_day', day)
                        self.telegram.notify('Educational draft ' + ident + '\n' + self.db.get(ident)['payload']['title'], key='draft:' + ident)
                self.scan_observations.update(phase='finished', drafts_created=created, attempted=attempted, seconds=round(time.monotonic() - started, 2), finished_at=utc())
                if created:
                    self.scan_observations['reason'] = 'Validated drafts created; publication gates apply'
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_18)

    def weekly(self):
        now = datetime.now(ZoneInfo(self.s.timezone))
        key = now.strftime('%G-W%V')
        if now.weekday() != self.s.report_weekday or (now.hour, now.minute) < (self.s.report_hour, self.s.report_minute):
            return
        if self.db.state('last_weekly_report') == key:
            return
        report = self.analytics.report()
        self.analytics.optimize(report)
        filename = 'weekly-' + key + '.json'
        Path(self.s.artifacts, filename).write_text(json.dumps(report, indent=2), encoding='utf-8')
        self.db.insert('report', {'file': filename, 'report': report}, 'generated', fingerprint=key)
        self.telegram.notify('Weekly report\n' + json.dumps(report, indent=2), key='weekly:' + key)
        self.db.set('last_weekly_report', key)

    async def cycle(self):
        if False:
            switches = None

        def _db_work_19():
            nonlocal switches
            self.runtime_status.stage('cycle_start')
            if time.monotonic() >= getattr(self, '_media_reconcile_after', 0):
                from .media_recovery import reconcile
                def media_active(status):
                    if status == 'chart_rendering':
                        return self.image_render_lock.locked() or bool(self.image_render_future and not self.image_render_future.done())
                    return bool(self.image_upload_task and not self.image_upload_task.done())
                recovered = reconcile(self.db, self.s, self.publisher.worker_owner, media_active)
                self._media_reconcile_after = time.monotonic() + 60
                if recovered:
                    self.image_observations['last_reconciliation'] = {'at': utc(), 'jobs': recovered}
            switches = getattr(self.db.conn, 'switches', 0)
            if switches != self.seen_switches:
                self.db.recover_submissions()
                self.seen_switches = switches
            if self.scan_task and self.scan_task.done():
                try:
                    self.scan_task.result()
                    self.scan_last_error = ''
                except asyncio.CancelledError:
                    pass
                except Exception as error:
                    self.scan_last_error = type(error).__name__
                    self.scan_observations.update(phase='failed', reason=self.scan_last_error, finished_at=utc())
                    logging.getLogger('square_desk').error(json.dumps(self.runtime_status.failure('background_scan', error)))
                    failure = self.runtime_status.last_failure
                    self.db.log('ERROR', 'Background scan failed: ' + self.scan_last_error + '; code=' + failure.get('code', 'internal_error') + '; location=' + failure.get('location', 'unavailable'))
                self.scan_task = None
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_19)
        await self.prepare_missing_images()
        self.start_image_upload()
        self.runtime_status.stage('expiring_drafts')
        for row in await run_db(self.db, lambda: self.db.list('draft', ['review', 'approved', 'queued'])):
            if False:
                event = None

            def _db_work_20():
                nonlocal event
                event = row['payload'].get('event')
                if event and utc() - event['as_of'] > self.s.draft_max_age:
                    self.db.update(row['id'], status='expired', clear_due=True)
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_20)
            await asyncio.sleep(0)
        if not self.telegram_task:
            await self.telegram.poll()
            await self.telegram.flush()

        def _db_work_21():
            self.campaigns.expire()
            self.runtime_status.stage('news_and_scan')
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_21)
        await self.news.poll(self)
        from .editorial_inbox import prepare_async
        await prepare_async(self)
        if await run_db(self.db, lambda: utc() - self.db.state('last_scan_attempt', 0) >= self.s.scan_seconds or self.db.state('scan_requested', False)):
            if not self.scan_task:

                def _db_work_22():
                    self.db.set('last_scan_attempt', utc())
                    self.db.set('scan_requested', False)
                    return (None, None)
                _db_control, _db_result = await run_db(self.db, _db_work_22)
                if self.background_scans and (not self.batch_seconds):
                    self.scan_task = asyncio.create_task(self.scan())
                else:
                    await self.scan()
        self.start_image_upload()
        if False:
            background_media = None

        def _db_work_23():
            nonlocal background_media
            background_media = self.s.live_enabled and (not self.s.paper_mode)
            self.runtime_status.stage('scheduling')
            self.scheduler.allocate(ready_media_only=background_media)
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_23)
        await asyncio.sleep(0)
        if not self.telegram_task:
            await self.telegram.poll()
            await self.telegram.flush()
        if await run_db(self.db, lambda: utc() >= self.db.state('publish_retry_after', 0)):
            for row in await run_db(self.db, lambda: self.scheduler.due()):
                self.runtime_status.stage('publishing')
                await self.publisher.publish(row['id'])
                if False:
                    after = None
                if False:
                    chart = None

                def _db_work_24():
                    nonlocal after, chart
                    after = self.db.get(row['id'])
                    if after['status'] in ('published', 'paper_published', 'manual_ready', 'uncertain'):
                        self.db.set('last_publication', utc())
                        if after['status'] == 'published':
                            from .scenario_receipts import capture
                            self._scenario_backfill_done = False
                            capture(self.db, after)
                            self._scenario_backfill_done = True
                        chart = '\nChart: sent with this post; Square receipt confirmed.' if after['status'] == 'published' and after['payload'].get('receipt', {}).get('adapter') == 'official_square_image' else ''
                        if chart and after['payload'].get('visual_mix',{}).get('kind') == 'illustration':
                            chart = chart.replace('Chart:', 'Illustration:', 1)
                        self.telegram.notify(f"Publication {row['id']}: {after['status']}" + chart, key='publish:' + row['id'])
                    return (None, None)
                _db_control, _db_result = await run_db(self.db, _db_work_24)
        if self.batch_seconds and self.image_upload_task:
            await self.image_upload_task

        def _db_work_25():
            self.runtime_status.stage('notifications_and_maintenance')
            self.policy_notice()
            self.runtime_status.progress_notice()
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_25)
        if not self.telegram_task:
            await self.telegram.flush()
        if False:
            size = None

        def _db_work_26():
            nonlocal size
            self.weekly()
            self.cleanup.maybe_start()
            if utc() - self.db.state('last_maintenance', 0) >= 3600:
                size = self.db.storage_bytes()
                self.db.set('storage_usage', {'postgres_database_bytes': size, 'checked_at': utc(), 'note': 'Database size only; Neon quota/history usage must be checked in Neon dashboard'})
                if self.db.postgres and size >= 350000000:
                    self.telegram.notify('Database size exceeds 350 MB. Check Neon storage/compute quotas and backups; do not delete publication history.', key='storage-warning:' + datetime.now(ZoneInfo(self.s.timezone)).date().isoformat())
                self.db.set('last_maintenance', utc())
            self.runtime_status.completed()
            self.runtime_status.stage('idle')
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_26)

    def policy_notice(self):
        if self.s.paper_mode or not self.s.live_enabled or (not self.s.telegram_token):
            return
        try:
            reviewed = datetime.fromisoformat(self.s.policy_reviewed)
            reviewed = reviewed.replace(tzinfo=ZoneInfo(self.s.timezone)) if reviewed.tzinfo is None else reviewed
        except ValueError:
            return
        now = utc()
        remaining = reviewed.timestamp() + self.s.policy_max_age_days * 86400 - now
        if remaining > 3 * 86400:
            return
        day = datetime.fromtimestamp(now, ZoneInfo(self.s.timezone)).date().isoformat()
        key = 'policy-review:' + self.s.policy_reviewed + ':' + day
        if getattr(self, '_policy_notice_key', None) == key:
            return
        text = 'Policy review expired; live publication is held. Review the policy and update DESK_POLICY_REVIEWED.' if remaining < 0 else 'Policy review expires within 3 days. Review before expiry and update DESK_POLICY_REVIEWED.'
        self.telegram.notify(text, key=key)
        self._policy_notice_key = key

    def prune_artifacts(self):
        import re
        cutoff = utc() - self.s.retention_days * 86400
        root = Path(self.s.artifacts).resolve()
        pending = self.db.list('draft', ['review', 'approved', 'queued', 'chart_rendering', 'uploading_image', 'preparing_media', 'sending', 'uncertain'])
        protected = {r['payload'].get('image') for r in pending}
        for path in root.iterdir():
            if path.is_symlink() or path.resolve().parent != root or path.name in protected:
                continue
            file_cutoff = utc() - self.s.image_retention_days * 86400 if path.suffix == '.png' else cutoff
            if re.fullmatch('(?:[a-f0-9]{32,64}|weekly-\\d{4}-W\\d{2})\\.(?:txt|png|json)', path.name) and path.stat().st_mtime < file_cutoff:
                path.unlink()

    async def heartbeat(self):
        while not self.stopping:

            def _db_work_27():
                try:
                    self.lease_owned = self.db.acquire_lease(self.owner, 120)
                except Exception as exc:
                    self.lease_owned = False
                    logging.getLogger('square_desk').error(json.dumps(self.runtime_status.failure('heartbeat', exc)))
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_27)
            if not self.lease_owned:
                await self.stop_scan()
                await self.telegram.stop_job()
                await self.stop_image_upload()
                if self.task:
                    self.task.cancel()
                return
            await asyncio.sleep(30)

    async def stop_scan(self):
        if self.scan_task:
            task = self.scan_task
            self.scan_task = None
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as error:
                logging.getLogger('square_desk').error('Scan stopped: %s', type(error).__name__)

    async def serve_telegram(self):
        while not self.stopping:
            if self.lease_owned:
                try:
                    await self.telegram.poll()
                    await self.telegram.flush()
                except Exception as error:
                    component = 'telegram_delivery' if self.telegram.control_runtime else 'telegram_control'
                    logging.getLogger('square_desk').error(json.dumps(self.runtime_status.failure(component, error)))
            else:
                await self.telegram.stop_job()
            await asyncio.sleep(3)

    async def observe_market(self):
        while not self.stopping:
            for symbol in self.s.symbols:
                for interval in (900, 3600):
                    try:
                        await self.pool.fetch(symbol, interval)
                    except (ProviderError, ValueError):
                        pass
            await asyncio.sleep(self.s.scan_seconds)

    async def finish_batch(self):
        await self.stop_image_upload()
        if self.heartbeat_task:
            self.heartbeat_task.cancel()
            try:
                await self.heartbeat_task
            except asyncio.CancelledError:
                pass
            self.heartbeat_task = None
        try:

            def _db_work_28():
                self.db.release_lease(self.owner)
                self.db.idle()
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_28)
        finally:
            self.lease_owned = False
            await self.stop_scan()

    async def run(self):
        while not self.stopping:
            batch_started = utc()
            try:
                if not self.lease_owned:

                    def _db_work_29():
                        self.lease_owned = self.db.acquire_lease(self.owner, 120)
                        return (None, None)
                    _db_control, _db_result = await run_db(self.db, _db_work_29)
                    if not self.lease_owned:
                        await asyncio.sleep(5)
                        continue

                    def _db_work_30():
                        self.db.recover()
                        return (None, None)
                    _db_control, _db_result = await run_db(self.db, _db_work_30)
                    self.heartbeat_task = asyncio.create_task(self.heartbeat())
                    logging.getLogger('square_desk').info('Worker lease acquired; scheduler active')
                await self.cycle()
                self.recovery_attempts = 0
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logging.getLogger('square_desk').error(json.dumps(self.runtime_status.failure('worker_cycle', exc)))
                try:

                    def _db_work_31():
                        self.db.log('ERROR', 'Worker cycle failed: ' + type(exc).__name__)
                        self.telegram.notify('A worker cycle failed. Review /errors; publication safety checks remain active.', key=f'worker_error:{int(utc() // 3600)}')
                        return (None, None)
                    _db_control, _db_result = await run_db(self.db, _db_work_31)
                except Exception:
                    raise
            if self.batch_seconds:
                await self.finish_batch()
                delay = max(600, self.batch_seconds - (utc() - batch_started))
                self.idle_until = utc() + delay
                await asyncio.sleep(delay)
                self.idle_until = 0
            else:
                await asyncio.sleep(10)

    async def supervise(self):
        while not self.stopping:
            try:
                await self.run()
                return
            except asyncio.CancelledError:
                if self.stopping:
                    raise
                logging.getLogger('square_desk').warning('Worker interrupted; waiting before safe restart')
            except Exception as exc:
                logging.getLogger('square_desk').error(json.dumps(self.runtime_status.failure('worker_supervisor', exc)))
            self.lease_owned = False
            await self.stop_scan()
            if self.heartbeat_task:
                self.heartbeat_task.cancel()
                try:
                    await self.heartbeat_task
                except asyncio.CancelledError:
                    pass
                self.heartbeat_task = None
            self.recovery_attempts += 1
            delay = self.batch_seconds or min(120, 5 * 2 ** min(self.recovery_attempts - 1, 5))
            self.runtime_status.stage('recovery_wait')
            self.idle_until = utc() + delay
            await asyncio.sleep(delay)
            self.idle_until = 0

    async def start(self):
        self.runtime_status.stage('acquiring_worker_lease')
        from .runtime_status import REVISION

        def _db_work_32():
            logging.getLogger('square_desk').warning('WORKER_STARTING revision=%s', REVISION)
            self.background_scans = True
            self.publisher.worker_owner = self.owner
            self.lease_owned = self.db.acquire_lease(self.owner, 120)
            return (None, None)
        _db_control, _db_result = await run_db(self.db, _db_work_32)
        if self.lease_owned:

            def _db_work_33():
                self.db.recover()
                self.seen_switches = getattr(self.db.conn, 'switches', 0)
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_33)
            self.heartbeat_task = asyncio.create_task(self.heartbeat())
        else:
            logging.getLogger('square_desk').info('Waiting for previous worker lease; HTTP ready, scheduler standby')
        self.pulse_task = asyncio.create_task(self.runtime_status.pulse())
        if self.independent_control and self.owned_client and (not self.batch_seconds) and self.s.telegram_polling and self.s.telegram_token:
            from .telegram_control import TelegramControl
            control = TelegramControl(self, asyncio.get_running_loop(), self.db.state('telegram_offset', 0))
            self.telegram.control_runtime = control
            await control.start()
        logging.getLogger('square_desk').warning('WORKER_READY lease_owned=%s telegram_poller=%s', self.lease_owned, 'independent' if self.telegram.control_runtime else 'worker_or_disabled')
        self.task = asyncio.create_task(self.supervise())
        self.manual.start()
        if not self.batch_seconds and self.s.telegram_polling and self.s.telegram_token:
            self.telegram_task = asyncio.create_task(self.serve_telegram())
        if self.market_cache:
            self.market_task = asyncio.create_task(self.observe_market())

    async def close(self):
        self.stopping = True
        self.runtime_status.stage('stopping')
        await self.manual.close()
        if self.telegram.control_runtime:
            await self.telegram.control_runtime.close()
        if self.pulse_task:
            self.pulse_task.cancel()
            try:
                await self.pulse_task
            except asyncio.CancelledError:
                pass
        await self.stop_scan()
        await self.cleanup.aclose()
        for task in (self.task, self.heartbeat_task, self.market_task, self.telegram_task):
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception as exc:
                    logging.getLogger('square_desk').error('Worker stopped with error: %s', type(exc).__name__)
        await self.telegram.stop_job()
        await self.stop_image_upload()
        self.image_executor.shutdown(wait=False, cancel_futures=True)
        try:

            def _db_work_34():
                self.db.release_lease(self.owner)
                return (None, None)
            _db_control, _db_result = await run_db(self.db, _db_work_34)
        finally:
            await self.client.aclose()
            await asyncio.to_thread(self.db.close)
