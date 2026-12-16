"""Concise presentation, never a substitute for evidence or duplicate checks."""
import re

# These are editorial questions, not claims that a pattern is present now.
# Numerical teaching examples in the source bank are not live asset facts.
TITLES = {
    59: 'High Daily Volume Does Not Promise an Easy Exit',
    64: 'What a Crossover Can Tell You About the Past',
    68: 'A Win Rate Leaves Out the Size of the Losses',
    72: 'A Green Daily Change Can Hide a Rough Journey',
    94: 'The Same Relative Volume Can Mean Different Things',
    96: 'What Does a Safe Haven Label Actually Establish?',
    105: 'The Winners You See and the Accounts You Do Not',
    106: 'Does Every Price Move Need a Grand Story?',
    109: 'A Run of Red Candles Does Not Promise a Bounce',
    120: 'The Reference Point Can Change the Story',
    127: 'A Flashy Candle Can Steal Attention From the Trend',
    130: 'Trending Is a Label, Not Confirmation',
    143: 'Why the Same Move Can Feel Large or Small',
    145: 'Repetition Does Not Turn a Rumor Into Evidence',
    182: 'What Changes When You Zoom Out?',
    196: 'What an Experienced Analyst Might Still Miss',
    228: 'Judge an Exit by the Rule, Not Just the Next Candle',
    240: 'A Shorter Timeframe Needs Fresher Evidence',
    260: 'The Beginner Who Skips the Warm-Up',
    279: 'Structure and Volume Are Different Keys',
    288: 'A Tide Line Is a Record, Not a Forecast',
    302: 'What Would Price and Momentum Disagreement Mean?',
    303: 'When Short and Daily Windows Tell Different Stories',
    308: 'Turnover and Relative Volume Answer Different Questions',
    309: 'Can a Crossover Disagree With the Broader Trend?',
    313: 'Moving Average Gaps: Trend or Overextension?',
    314: 'A Short Pause Inside a Longer Move',
    315: 'What Does Neutral Momentum Leave Unanswered?',
    317: 'What Would a Sharp Move Near Support Establish?',
    320: 'The Intraday Move Needs a Longer View',
    321: 'What If Price Sits Between Its Moving Averages?',
    326: 'A Turn Before Resistance Is Still a Question',
    327: 'A Higher Low Does Not Reveal Who Bought',
    328: 'Different Windows Can Produce Different Rankings',
    329: 'Would Indicator Agreement Be Independent Evidence?',
    336: 'ATR Adds Scale, Not a Statistical Proof',
    342: 'Volume and RSI Do Not Measure the Same Thing',
    343: 'A Scenario Needs an Expiry Rule',
    349: 'What Would Make a Recovery More Convincing?',
    357: 'A Watchlist Leader Is Not the Whole Market Leader',
    364: 'Compare Volatility Before Comparing Percentage Moves',
    377: 'Direction and VWAP Position Can Tell Different Stories',
    381: 'A Benchmark Helps Only When Its Evidence Is Fresh',
    390: 'Are These Peers Being Compared on the Same Basis?',
    403: 'When a Short Trade Becomes a Long Thesis',
    404: 'Myth: Low RSI Owes You a Bounce',
    408: 'Just Watching Can Still Become an Impulsive Click',
    411: 'A Lower Price Does Not Automatically Mean Lower Risk',
    428: 'Zoom In Enough and a Wiggle Looks Like a Canyon',
    436: 'The Hypothetical Trend That Waits for Your Laptop to Close',
    459: 'A Short Chart Is Not an Easy Income Plan',
    474: 'Candles Cannot Identify Whales or Insiders',
}

QUESTIONS = {
    1: ('Chasing this move or waiting for a pullback?', 'Staying patient or feeling the FOMO right now?'),
    2: ('Real breakout or classic fakeout: which side are you on?', 'Continuation next or quick rejection here?'),
    3: ('Be honest: sticking to your levels or trading the candle?', 'Buying the dip or waiting for a lower sweep?'),
    4: ('Entering here or sitting on hands for a cleaner retest?', 'Strong momentum or overextended chop?'),
    5: ('Tight stop or giving this volatility room to breathe?', 'Would you take profits here or let it ride?'),
    6: ('Bullish continuation or liquidity trap: what is your read?', 'Watching the chart or already positioned?'),
    7: ('Clean close above resistance or rejection back into range?', 'What level flips your bias on this chart?'),
    8: ('Riding the leader or rotating into the laggard?', 'Which ticker has the cleaner setup today?'),
    9: ('Patient sniper or instant green-candle clicker?', 'How many times has this exact trap caught you?'),
    10: ('Bold targets or clear invalidation: what matters more?', 'Bullish or bearish from these levels?'),
}

def concept_title(concept):
    title = TITLES.get(concept['id'], concept['title'].replace('$SYMBOL:', '').replace('$SYMBOL', '').strip())
    # Existing word, claim, numeric and semantic checks still inspect the result.
    # We/our/never/always are not, by themselves, evidence of a false claim.
    return title.replace('\u2014', ': ').replace('\ufffd', ' ')[:110]


def preview_instruction():
    return (' Write in crisp, natural Crypto Twitter / Binance Square trader English for fast mobile reading. '
            'Start with one punchy hook line under 110 characters with {{ticker}} in the first five words. '
            'Follow with 2-3 ultra-short scannable lines or bullet points covering only the key live levels and volume clue. '
            'Natural trader phrasing (fakeout, retest, sweep, dip-buying, FOMO, chop) is encouraged when backed by the candles. '
            'Avoid academic textbook phrases like "hypothetical mechanism" or "thought experiment". '
            'Do not claim what whales or insiders are doing; do not promise guaranteed profits, breakouts or traps. '
            'Keep all caveats, complete sentences, and the configured word count intact. ')

def readable_opening(body, symbol):
    # Ensure one clean $SYMBOL cashtag in the opening without gluing it onto a short heading.
    body = re.sub(r'^(\$?' + re.escape(symbol) + r')\s*:\s*\$?' + re.escape(symbol) + r'\b', '$' + symbol, body, flags=re.I)
    lines = body.split('\n', 1)
    first_line = lines[0].strip()
    rest = lines[1] if len(lines) > 1 else ''
    # If line 1 is a short plain-text heading (1-4 words, no punctuation), check/insert $SYMBOL on the content line instead.
    if rest and len(first_line.split()) <= 4 and not re.search(r'[.!?]$', first_line):
        clean_heading = re.sub(r'^\$?' + re.escape(symbol) + r'\s+', '', first_line, flags=re.I).strip()
        if '$' + symbol in rest[:140]:
            return clean_heading + '\n' + rest
        return clean_heading + '\n$' + symbol + ' ' + rest.lstrip()
    first = re.split(r'(?<=[.!?])\s+|\n', body, maxsplit=1)[0]
    if '$' + symbol in first:
        return body
    if re.match(r'^' + re.escape(symbol) + r'\b', body, flags=re.I):
        return re.sub(r'^' + re.escape(symbol) + r'\b', '$' + symbol, body, count=1, flags=re.I)
    return '$' + symbol + ' ' + body
