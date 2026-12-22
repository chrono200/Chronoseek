#!/usr/bin/env python3
"""ChronoSeek: lightweight multi-provider search and page extraction server."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
from html.parser import HTMLParser
import json, re, time, threading, os, socket, ipaddress, html as html_lib
from core.search_manager import SearchManager
from core.query import build_query_plan
from core.ranking import tokens as ranking_tokens

HOST = '127.0.0.1'
PORT = int(os.environ.get('PORT', '8787'))
VERSION = '3.0.2-dev'
ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, 'public')
UA = ('Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36')
CACHE, CACHE_LOCK = {}, threading.Lock()
CACHE_TTL = 180
MAX_BODY = 12000
NOISE = ('privacy policy','terms of service','cookie policy','sign in','log in',
         'subscribe','advertisement','sponsored','related articles','you may also like',
         'table of contents','newsletter')


def clean(value=''):
    value = html_lib.unescape(str(value or ''))
    value = re.sub(r'\[[^\]]{1,16}\]', '', value)
    return re.sub(r'\s+', ' ', value).strip()


def terms(query):
    """Use the same technical-token rules as local BM25 ranking."""
    return ranking_tokens(query)


def score(text, query, url=''):
    """Score exact token overlap; never treat a substring as a query match."""
    words = list(dict.fromkeys(terms(query)))
    if not words:
        return 0.0
    hay_words = set(terms((text or '') + ' ' + (url or '')))
    hits = sum(1 for word in words if word in hay_words)
    coverage = hits / len(words)
    value = hits * 2.5 + coverage * 5.0
    phrase = ' '.join(words)
    text_phrase = ' '.join(terms(text or ''))
    if phrase and phrase in text_phrase:
        value += 2.5
    if re.search(r'stackoverflow\.com|learn\.microsoft\.com|developer\.mozilla\.org|github\.com|docs\.', url, re.I): value += 1.5
    if re.search(r'pinterest|facebook|instagram|tiktok|quora|reddit', url, re.I): value -= 3
    if re.search(r'/tag/|/category/|/author/', url, re.I): value -= 2
    return value


def passage_match(text, query):
    """Return matched query-term count and coverage for one passage."""
    query_terms = list(dict.fromkeys(terms(query)))
    if not query_terms:
        return 0, 0.0
    passage_terms = set(terms(text or ''))
    matched = sum(1 for term in query_terms if term in passage_terms)
    return matched, matched / len(query_terms)


def required_passage_matches(query):
    count = len(set(terms(query)))
    return 0 if count == 0 else max(1, (count + 1) // 2)


def relevant_blocks(query, text):
    """Return only sentence-sized passages with meaningful query coverage."""
    required = required_passage_matches(query)
    if not required:
        return []
    blocks = []
    for block in text_blocks(text):
        matched, _ = passage_match(block, query)
        if matched >= required:
            blocks.append(block)
    return sorted(blocks, key=lambda block: score(block, query), reverse=True)


def classify(query, chosen):
    if chosen and chosen != 'auto': return chosen
    q = query.lower()
    if re.match(r'^how\s+to\b', q): return 'howto'
    if re.search(r'\b(code|script|python|javascript|powershell|terminal|command|function|loop|program)\b', q): return 'code'
    if re.search(r'\bvs\.?\b', q): return 'compare'
    if re.search(r'\b(population|capital|how old|when was|who is)\b', q): return 'facts'
    return 'summary'


def safe_public_url(url):
    """Reject non-HTTP(S), credential-bearing, local and non-public destinations."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        host = parsed.hostname.encode('idna').decode('ascii').lower().rstrip('.')
        if host == 'localhost' or host.endswith(('.local', '.internal')):
            return False
        port = parsed.port if parsed.port is not None else (443 if parsed.scheme == 'https' else 80)
        if not 1 <= port <= 65535:
            return False
        try:
            addresses = [ipaddress.ip_address(host.strip('[]'))]
        except ValueError:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
        return bool(addresses) and all(address.is_global for address in addresses)
    except Exception:
        return False


class SafeRedirectHandler(HTTPRedirectHandler):
    """Validate every redirect target instead of trusting urllib's default redirector."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old_scheme = urlparse(req.full_url).scheme.lower()
        new_scheme = urlparse(newurl).scheme.lower()
        if old_scheme == 'https' and new_scheme != 'https':
            raise ValueError('Blocked an HTTPS-to-HTTP redirect.')
        if not safe_public_url(newurl):
            raise ValueError('Blocked a redirect to a non-public or invalid URL.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


SAFE_OPENER = build_opener(SafeRedirectHandler())


def fetch(url, limit=2_000_000, timeout=10, allow_search_host=False):
    if not allow_search_host and not safe_public_url(url):
        raise ValueError('Blocked a non-public or invalid URL.')
    req = Request(url, headers={
        'User-Agent': UA,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Cache-Control': 'no-cache'
    })
    with SAFE_OPENER.open(req, timeout=timeout) as response:
        final_url = response.geturl()
        if not allow_search_host and not safe_public_url(final_url):
            raise ValueError('Blocked an unsafe final response URL.')
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError('Source page exceeded the configured size limit.')
        charset = response.headers.get_content_charset() or 'utf-8'
        return data.decode(charset, errors='replace'), response.headers.get('Content-Type', '')


class SearchHTMLParser(HTMLParser):
    """Provider-tolerant parser: records linked headings and useful result anchors."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results, self.anchor, self.anchor_attrs = [], None, {}
        self.anchor_text, self.heading_depth, self.skip = [], 0, 0
        self.context_text = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('script','style','noscript','svg'): self.skip += 1
        if tag == 'a' and self.anchor is None:
            self.anchor = a.get('href', '')
            self.anchor_attrs = a
            self.anchor_text = []
            self.heading_depth = 0
        elif self.anchor is not None and tag in ('h2','h3','h4','strong','b'):
            self.heading_depth += 1

    def handle_data(self, data):
        if self.skip: return
        if self.anchor is not None: self.anchor_text.append(data)

    def handle_endtag(self, tag):
        if tag in ('script','style','noscript','svg') and self.skip:
            self.skip -= 1
        if self.anchor is not None and tag in ('h2','h3','h4','strong','b') and self.heading_depth:
            self.heading_depth -= 1
        if tag == 'a' and self.anchor is not None:
            title = clean(' '.join(self.anchor_text))
            href = self.anchor
            attrs = self.anchor_attrs
            classes = attrs.get('class','')
            # Ignore empty controls and obvious navigation links.
            if title and len(title) > 4:
                self.results.append({'title': title, 'href': href, 'class': classes})
            self.anchor, self.anchor_attrs, self.anchor_text = None, {}, []


class PageTextParser(HTMLParser):
    BLOCK = {'p','div','li','br','h1','h2','h3','h4','pre','tr','section','article','main'}
    SKIP = {'script','style','nav','footer','header','aside','form','noscript','svg',
            'button','template','iframe','object','head'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.codes, self.skip_stack = [], [], []
        self.code_depth, self.code_buffer = 0, []
        self.title, self.in_title = [], False

    @staticmethod
    def _is_hidden(attrs):
        if 'hidden' in attrs or attrs.get('aria-hidden', '').lower() == 'true':
            return True
        style = attrs.get('style', '').lower().replace(' ', '')
        return bool(re.search(r'(?:display:none|visibility:hidden|content-visibility:hidden)', style))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'title':
            self.in_title = True
        if tag in self.SKIP or self._is_hidden(attrs):
            self.skip_stack.append(tag)
            return
        if self.skip_stack or tag == 'title':
            return
        if tag in ('pre','code'):
            if self.code_depth == 0:
                self.code_buffer = []
            self.code_depth += 1
        if tag in self.BLOCK:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False
        if self.skip_stack:
            if tag in self.skip_stack:
                index = len(self.skip_stack) - 1 - self.skip_stack[::-1].index(tag)
                del self.skip_stack[index:]
            return
        if tag in ('pre','code') and self.code_depth:
            self.code_depth -= 1
            if self.code_depth == 0:
                code = ''.join(self.code_buffer).strip()
                if 12 < len(code) < 5000:
                    self.codes.append(code)
                self.code_buffer = []
        if tag in self.BLOCK:
            self.parts.append('\n')

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
            return
        if self.skip_stack:
            return
        self.parts.append(data)
        if self.code_depth and sum(map(len, self.code_buffer)) < 5000:
            self.code_buffer.append(data)


def normalize_result(href, title, snippet, base):
    href = html_lib.unescape(href or '')
    if href.startswith('//'): href = 'https:' + href
    href = urljoin(base, href)
    parsed = urlparse(href)
    if href.startswith('https://www.google.com/url?') or href.startswith('http://www.google.com/url?'):
        href = parse_qs(parsed.query).get('q', [''])[0]
        parsed = urlparse(href)
    if parsed.scheme not in ('http','https') or not parsed.hostname: return None
    host = parsed.hostname.lower()
    if any(x in host for x in ('google.', 'bing.com', 'duckduckgo.com', 'mojeek.com', 'yahoo.com')): return None
    domain = (parsed.hostname or '').removeprefix('www.')
    title, snippet = clean(title), clean(snippet)
    if not title or len(title) < 5: return None
    return {'title': title[:240], 'url': href, 'domain': domain,
            'snippet': snippet[:600], 'rank': 0.0}


def parse_provider(html, provider, query):
    parser = SearchHTMLParser(); parser.feed(html)
    results, seen = [], set()
    base = {'Google':'https://www.google.com', 'Bing':'https://www.bing.com',
            'DuckDuckGo':'https://html.duckduckgo.com', 'Mojeek':'https://www.mojeek.com'}[provider]
    for entry in parser.results:
        href, title, classes = entry['href'], entry['title'], entry['class'].lower()
        # Provider result selectors; generic anchors are accepted only when likely to be results.
        if provider == 'DuckDuckGo' and 'result__a' not in classes and 'result__url' not in classes: continue
        if provider == 'Bing' and 'b_algo' not in classes and not re.search(r'\.(?:microsoft|github|stackoverflow|wikipedia)\.', href):
            # Bing often puts class on parent, so retain relevant external links conservatively.
            pass
        if provider == 'Mojeek' and not classes and len(title) < 12: continue
        item = normalize_result(href, title, '', base)
        if not item or item['url'] in seen: continue
        seen.add(item['url'])
        item['rank'] = score(title, query, item['url'])
        # Fail closed: ignore navigation/dictionary/advertising links with no query-token match.
        if item['rank'] < 3.0: continue
        results.append(item)
    # Google/Bing can expose result cards as anchors without semantic classes.
    results.sort(key=lambda x:x['rank'], reverse=True)
    return results[:12]


def search_web(query):
    """Search independent providers concurrently and normalize their results."""
    manager = SearchManager(workers=4, retries=1)
    results, errors = manager.search(query, limit=24)
    # Keep only candidates with measurable query relevance. This is deliberately
    # conservative: an empty result set is better than unrelated filler.
    accepted = [item for item in results if item.relevance >= 3.0]
    if not accepted:
        detail = ' | '.join(errors) if errors else 'providers returned no sufficiently relevant pages'
        raise RuntimeError('No relevant web results. ' + detail)
    normalized = []
    for item in accepted[:12]:
        normalized.append({
            'title': item.title,
            'url': item.url,
            'domain': item.domain,
            'snippet': item.snippet,
            'rank': item.relevance,
            'provider': item.provider,
        })
    return normalized, errors


def read_page(item, query=''):
    # Provider snippets remain metadata; never treat them as fetched page text.
    fallback = {**item, 'text':'', 'excerpt':'', 'snippets':[]}
    try:
        if not safe_public_url(item['url']):
            return fallback
        page, ctype = fetch(item['url'], limit=1_500_000, timeout=8)
        media_type = (ctype or '').split(';', 1)[0].strip().lower()
        looks_html = bool(re.search(r'<(?:!doctype\s+html|html\b)', page[:1000], re.I))
        if media_type:
            if media_type not in ('text/html', 'application/xhtml+xml'):
                return fallback
        elif not looks_html:
            return fallback
        parser = PageTextParser()
        parser.feed(page)
        text = re.sub(r'\s+', ' ', ' '.join(parser.parts)).strip()[:16000]
        codes = []
        page_context = item.get('title', '') + ' ' + item.get('snippet', '') + ' ' + text[:1800]
        page_is_relevant = passage_match(page_context, query)[0] >= required_passage_matches(query)
        if page_is_relevant:
            for code in parser.codes:
                code = code.strip()
                if code not in codes and 12 < len(code) < 2500:
                    codes.append(code)
        sentences = [clean(x) for x in re.split(r'(?<=[.!?])\s+|\n+', text)
                     if 40 < len(clean(x)) < 600 and not any(n in x.lower() for n in NOISE)]
        if query:
            required = required_passage_matches(query)
            sentences = [sentence for sentence in sentences
                         if passage_match(sentence, query)[0] >= required]
        sentences.sort(key=lambda x: score(x, query, item['url']), reverse=True)
        excerpt = ' '.join(sentences[:3])
        return {**item, 'text':text, 'excerpt':excerpt, 'snippets':codes[:4]}
    except Exception:
        return fallback


def text_blocks(text):
    return [clean(x) for x in re.split(r'(?<=[.!?])\s+|\n+', text)
            if 40 < len(clean(x)) < 600 and not any(n in x.lower() for n in NOISE)]


def extract_steps(text, query=''):
    lines = [clean(x) for x in re.split(r'[\n•]+', text) if clean(x)]
    explicit = []
    for line in lines:
        match = re.match(r'^(?:step\s*)?\d{1,2}[.)\s:-]+(.{15,350})$', line, re.I)
        if match:
            explicit.append(match.group(1))
    candidates = explicit if len(explicit) >= 2 else [
        sentence for sentence in text_blocks(text)
        if re.search(r'first|next|then|after|finally|click|open|type|run|select|create|press|enter|install|save', sentence, re.I)
    ]
    if query:
        required = required_passage_matches(query)
        candidates = [step for step in candidates if passage_match(step, query)[0] >= required]
    return candidates[:7 if len(explicit) >= 2 else 5]


def make_answer(mode, query, docs):
    """Select extractive passages only when they contain enough query evidence."""
    top = docs[:5]
    combined = '\n'.join(d.get('text','') for d in top)
    if mode in ('code','howto'):
        snippets = [s for d in top for s in d.get('snippets',[])]
        if snippets:
            snippets.sort(key=lambda s: score(s, query) + min(len(s),1000)/1000, reverse=True)
            chosen = snippets[0]
            lang = 'PowerShell' if re.search(r'powershell|windows terminal',query,re.I) else ('Python' if 'python' in query.lower() else ('JavaScript' if re.search(r'javascript|node',query,re.I) else 'Code'))
            source = next((d['domain'] for d in top if chosen in d.get('snippets',[])), 'a source page')
            return {'kind':'code','language':lang,'content':chosen[:2500],
                    'explanation':'Code extracted from ' + source + '. Check the linked source for context and version details.'}
        if mode == 'howto':
            steps = [s for d in top for s in extract_steps(d.get('text',''), query)]
            if steps:
                return {'kind':'steps','items':steps[:6]}
    blocks = relevant_blocks(query, combined)
    if mode == 'facts':
        return {'kind':'text','text':blocks[0]} if blocks else None
    if mode == 'compare':
        parts = re.split(r'\bvs\.?\b', query, flags=re.I)
        if len(parts) >= 2:
            a,b = [x.strip() for x in parts[:2]]
            left_blocks = relevant_blocks(a, ' '.join(d.get('text','') for d in top))
            right_blocks = relevant_blocks(b, ' '.join(d.get('text','') for d in top))
            left, right = ' '.join(left_blocks[:2]), ' '.join(right_blocks[:2])
            if left or right:
                return {'kind':'compare','columns':[a,b],
                        'rows':[[left or 'No strong matching passage found.', right or 'No strong matching passage found.']]}
    answer = ' '.join(blocks[:3])
    return {'kind':'text','text':answer} if answer else None


def do_search(payload):
    query = clean(payload.get('query',''))[:220]
    if len(query) < 2: raise ValueError('Enter a longer search query.')
    mode = classify(query, payload.get('mode','auto'))
    key = mode + '::' + query.lower(); now = time.time()
    with CACHE_LOCK:
        cached = CACHE.get(key)
        if cached and now - cached[0] < CACHE_TTL: return cached[1]
    query_plan = build_query_plan(query)
    provider_errors = []
    results, provider_errors = search_web(('how to ' + query) if mode == 'howto' and not re.match(r'^how to',query,re.I) else query)
    # Fetch pages concurrently to keep mobile searches reasonably quick.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        docs = list(pool.map(lambda item: read_page(item, query), results[:7])) if results else []
    docs = [d for d in docs if len(d.get('text') or d.get('snippet','')) > 20]
    docs.sort(key=lambda d: score(d['title']+' '+d['snippet']+' '+d.get('text','')[:1800], query, d['url']), reverse=True)
    sources = [{k:d.get(k,'') for k in ('title','url','domain','snippet','excerpt')} for d in docs[:8]]
    answer = make_answer(mode, query, docs)
    data = {'query':query,'mode':mode,'answer':answer,'sources':sources,
            'intent':query_plan.intent,
            'provider':(results[0].get('provider','Web search') if results else 'Web search'),
            'notice':'Passages and code samples are extracted and ranked locally from public web pages. No generative AI composes answers. Verify important details against the original sources.',
            'diagnostics': {'fallbacks_used': sorted(set(d.get('provider','') for d in results)), 'provider_warnings':provider_errors}}
    with CACHE_LOCK:
        CACHE[key] = (now, data)
        if len(CACHE) > 80: CACHE.pop(next(iter(CACHE)))
    return data


class Handler(BaseHTTPRequestHandler):
    server_version = 'ChronoSeek/' + VERSION
    def send_data(self, status, data, content_type='application/json; charset=utf-8'):
        raw = data if isinstance(data, bytes) else data.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            # Browser canceled a request while navigating; not a server failure.
            pass
    def do_OPTIONS(self):
        self.send_response(204); self.send_header('Access-Control-Allow-Methods','POST, GET, OPTIONS'); self.send_header('Access-Control-Allow-Headers','Content-Type'); self.end_headers()
    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/api/health':
            return self.send_data(200, json.dumps({'ok':True,'service':'ChronoSeek','version':VERSION,'search':'Google, Bing, DuckDuckGo and Brave HTML adapters','intelligence':'local query planning, ranking and extraction','remote_ai':False}))
        if path == '/': path = '/index.html'
        target = os.path.abspath(os.path.join(PUBLIC, path.lstrip('/')))
        if not target.startswith(os.path.abspath(PUBLIC) + os.sep) or not os.path.isfile(target):
            return self.send_data(404, 'Not found', 'text/plain; charset=utf-8')
        ext = os.path.splitext(target)[1].lower()
        ctype = {'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.js':'application/javascript; charset=utf-8','.svg':'image/svg+xml'}.get(ext,'application/octet-stream')
        with open(target,'rb') as file: return self.send_data(200,file.read(),ctype)
    def do_POST(self):
        if urlparse(self.path).path != '/api/search': return self.send_data(404,json.dumps({'error':'Not found'}))
        try:
            length = int(self.headers.get('Content-Length','0'))
            if length <= 0 or length > MAX_BODY: return self.send_data(413,json.dumps({'error':'Request is empty or too large.'}))
            payload = json.loads(self.rfile.read(length) or b'{}')
            if not isinstance(payload,dict): raise ValueError('Invalid search request.')
            data = do_search(payload)
            self.send_data(200,json.dumps(data,ensure_ascii=False))
        except ValueError as exc:
            self.send_data(400,json.dumps({'error':str(exc)}))
        except Exception as exc:
            message = str(exc) or 'Search provider unavailable.'
            print('Search error:',message,flush=True)
            self.send_data(502,json.dumps({'error':message}))
    def log_message(self, fmt, *args):
        if '/favicon.ico' in str(args[0] if args else ''): return
        print('%s - %s' % (self.address_string(),fmt%args),flush=True)


if __name__ == '__main__':
    print('ChronoSeek %s running at http://127.0.0.1:%s' % (VERSION, PORT), flush=True)
    print('Search providers: Google, Bing, DuckDuckGo and Brave (concurrent)', flush=True)
    print('Local relevance ranking · No remote AI · Python standard library only. Ctrl+C to stop.', flush=True)
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
