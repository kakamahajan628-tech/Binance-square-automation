from datetime import datetime
from zoneinfo import ZoneInfo
from .models import utc, digest
from .compliance import Compliance
from .planning import PlanningStore
from copy import copy
from .media import prepared_image_url


class Scheduler:
    def __init__(self, settings, store, checker):
        self.s, self.db, self.checker = settings, store, checker
        self.policy = Compliance(settings, store)
        self.last_plan={}

    def allocate(self, now=None, *, ready_media_only=False):
        now = utc() if now is None else now
        db = PlanningStore(self.db)
        policy = Compliance(self.s, db)
        checker = copy(self.checker)
        checker.db = db
        if db.state('paused', False) or db.state('emergency_stop', False):
            self.last_plan={'at':now,'reason':'Publishing paused','eligible':0}
            return
        if db.state('publisher_blocked',False):
            self.last_plan={'at':now,'reason':'Publisher restricted','eligible':0}
            return
        rows = db.list('draft', ['approved', 'queued'])
        # Rebuild queued slots each cycle. Priority content takes the first available
        # slot; lower priority conflicts move later without ignoring platform limits.
        for row in rows:
            db.update(row['id'], status='approved', clear_due=True)
        rows.sort(key=lambda r: (-r['payload']['priority'], r['created']))
        counts={'queued':0,'waiting_media':0,'withheld':0}
        last_reason='No approved drafts'
        for row in rows:
            draft = row['payload']
            if draft.get('event') and now - draft['event']['as_of'] > self.s.draft_max_age:
                db.update(row['id'], status='expired', clear_due=True)
                counts['withheld'] += 1
                last_reason = 'Draft evidence expired'
                continue
            if ((self.s.require_post_image and not draft.get('image')) or
                    (ready_media_only and draft.get('image') and not prepared_image_url(draft, self.s.square_key))):
                # An upload must not reserve a slot ahead of ready text posts.
                counts['waiting_media']+=1
                last_reason='Image upload pending'
                continue
            base_start = max(now, draft.get('not_before', now))
            # Safe organic jitter (0-1 min for breaking news, 2-7 min for regular posts)
            # bounded so it never pushes drafts past draft_max_age (default 30 min).
            if draft.get('priority', 0) >= 90:
                jitter_sec = (int(digest([row['id'], 'jitter'])[:4], 16) % 2) * 60
            else:
                jitter_sec = (2 + (int(digest([row['id'], 'jitter'])[:4], 16) % 6)) * 60
            # Cap jitter so at least 2 min of freshness headroom remains.
            if draft.get('event') and draft['event'].get('as_of'):
                remaining = self.s.draft_max_age - (base_start - draft['event']['as_of']) - 120
                jitter_sec = max(0, min(jitter_sec, int(remaining)))
            candidate = base_start + jitter_sec
            if draft['category'] == 'education':
                audience = db.state('audience_hours', {})
                choices = []
                for minutes in range(24 * 60):
                    ts = candidate + minutes * 60
                    hour = datetime.fromtimestamp(ts, ZoneInfo(self.s.timezone)).hour
                    if hour in self.s.publishing_hours and str(hour) in audience:
                        choices.append((audience[str(hour)]['mean_engagement_rate'], -ts))
                if choices:
                    candidate = -max(choices)[1]
            placed = False
            for _ in range(24 * 60):
                errors = checker.check(draft, candidate)
                if errors and candidate > base_start:
                    # Never let organic jitter block a draft that is still fresh right now.
                    fallback_errors = checker.check(draft, base_start)
                    if not fallback_errors:
                        candidate = base_start
                        errors = []
                if errors:
                    last_reason='Draft validation or freshness: ' + str(errors[0])[:80]
                    break
                gate=policy.gate(row, candidate, scheduled=True)
                if not gate:
                    db.update(row['id'], status='queued', due=candidate)
                    placed = True
                    counts['queued']+=1
                    last_reason='Eligible drafts scheduled'
                    break
                last_reason=gate
                candidate += 60
            if not placed and draft.get('event') and now - draft['event']['as_of'] > self.s.draft_max_age:
                db.update(row['id'], status='expired')
            if not placed:counts['withheld']+=1
        db.flush()
        self.last_plan={'at':now,'reason':last_reason,'eligible':len(rows),**counts}

    def due(self, now=None):
        now = utc() if now is None else now
        return sorted([r for r in self.db.list('draft', ['queued']) if r['due'] is not None and r['due'] <= now],
                      key=lambda r: (-r['payload']['priority'], r['due']))

    def reschedule(self, ident, timestamp):
        row = self.db.get(ident)
        if not row or row['kind'] != 'draft' or row['status'] not in ('review', 'approved', 'queued'):
            raise ValueError('Draft cannot be rescheduled')
        date = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        if date.tzinfo is None:
            date = date.replace(tzinfo=ZoneInfo(self.s.timezone))
        p = row['payload']
        p['not_before'] = date.timestamp()
        if p['not_before'] < utc():
            raise ValueError('Reschedule time must be in the future')
        self.db.update(ident, payload=p, status='review' if row['status'] == 'review' else 'approved', clear_due=True)
