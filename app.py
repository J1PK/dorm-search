"""
院校宿舍查询系统 - 后端服务
University Dormitory Search System - Backend
"""

import os
import re
import json
import hashlib
import time
import logging
from datetime import datetime
from urllib.parse import quote, urljoin
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutureTimeoutError

from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv
import requests
from bs4 import BeautifulSoup

from data_loader import (
    get_dorm_keywords, get_image_noise_patterns, get_noise_domains,
    get_min_filename_length, get_content_selectors, get_image_attrs,
    get_valid_suffixes, get_school_noise_words,
    get_org_suffixes, get_org_noise_words,
    get_headers as _get_headers_cfg, get_engine_config,
    get_image_search_config, get_scrape_config, get_geocode_config,
    build_demo_results, build_college_info,
)

load_dotenv()

# --- Configuration ---
class Config:
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    FLASK_HOST = os.getenv("FLASK_HOST", "0.0.0.0")
    FLASK_PORT = int(os.getenv("FLASK_PORT", "5000"))
    FLASK_DEBUG = os.getenv("FLASK_DEBUG", "true").lower() == "true"
    SEARCH_MAX_RESULTS = int(os.getenv("SEARCH_MAX_RESULTS", "10"))
    SCRAPE_TIMEOUT = int(os.getenv("SCRAPE_TIMEOUT", "5"))
    CACHE_TTL = int(os.getenv("CACHE_TTL", "3600"))

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)

# --- CORS Support ---
@app.after_request
def after_request(response):
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    return response

# --- Load University Database ---
UNIVERSITIES = []
try:
    with open('universities.json', 'r', encoding='utf-8') as f:
        UNIVERSITIES = json.load(f)
    logger.info(f"Loaded {len(UNIVERSITIES)} universities from database")
except Exception as e:
    logger.warning(f"Failed to load universities.json: {e}")

KNOWN_UNI_NAMES = {u['name'] for u in UNIVERSITIES}

# --- Simple Cache ---
_cache = {}

def cache_get(key):
    if key in _cache:
        entry = _cache[key]
        if time.time() - entry['ts'] < Config.CACHE_TTL:
            return entry['data']
        del _cache[key]
    return None

def cache_set(key, data):
    _cache[key] = {'ts': time.time(), 'data': data}

def find_university(name):
    name_lower = name.strip().lower()
    for u in UNIVERSITIES:
        if u['name'].lower() == name_lower:
            return u
    for u in UNIVERSITIES:
        if name_lower in u['name'].lower() or u['name'].lower() in name_lower:
            return u
    for u in UNIVERSITIES:
        if name_lower in u.get('city', '').lower() or name_lower in u.get('province', '').lower():
            return u
    return None

def _get_headers():
    """获取桌面端请求头（从配置文件加载）"""
    return dict(_get_headers_cfg('desktop'))

# ============================================================
# Search Engines (all run in parallel, 3s timeout each)
# ============================================================

def _search_bing(query, max_results=10):
    results = []
    try:
        cfg = get_engine_config('bing')
        session = requests.Session()
        session.headers.update(_get_headers_cfg('mobile'))
        
        session.get(cfg['homepage'], timeout=cfg['timeout'])
        
        url = cfg['search_url'].format(query_encoded=quote(query))
        resp = session.get(url, timeout=cfg['timeout'])
        soup = BeautifulSoup(resp.text, 'lxml')
        
        for item in soup.select(cfg['result_selector'])[:max_results]:
            title_el = item.select_one(cfg['title_selector'])
            snippet_el = item.select_one(cfg['snippet_selector'])
            if title_el:
                results.append({
                    'title': title_el.get_text(strip=True),
                    'url': title_el.get('href', ''),
                    'snippet': snippet_el.get_text(strip=True) if snippet_el else '',
                })
    except Exception:
        pass
    return results

def _search_ddg_html(query, max_results=10):
    results = []
    try:
        cfg = get_engine_config('ddg_html')
        resp = requests.post(cfg['search_url'],
                           data={'q': query}, headers=_get_headers(), timeout=cfg['timeout'])
        if resp.status_code == 202:
            return results
        soup = BeautifulSoup(resp.text, 'html.parser')
        for r in soup.select(cfg['result_selector'])[:max_results]:
            title_el = r.select_one(cfg['title_selector'])
            snippet_el = r.select_one(cfg['snippet_selector'])
            link_el = r.select_one(cfg['link_selector'])
            if title_el:
                link_text = link_el.get_text(strip=True) if link_el else ''
                if not link_text.startswith('http'):
                    a_tag = title_el.find('a')
                    link_text = a_tag.get('href', '') if a_tag else link_text
                results.append({
                    'title': title_el.get_text(strip=True),
                    'url': link_text,
                    'snippet': snippet_el.get_text(strip=True) if snippet_el else '',
                })
    except Exception:
        pass
    return results

def _search_ddg_lite(query, max_results=10):
    results = []
    try:
        cfg = get_engine_config('ddg_lite')
        url = cfg['search_url'].format(query_encoded=quote(query))
        resp = requests.get(url, headers=_get_headers(), timeout=cfg['timeout'])
        if resp.status_code == 202:
            return results
        soup = BeautifulSoup(resp.text, 'html.parser')
        for row in soup.select('table tr')[1:max_results+1]:
            cols = row.select('td')
            if len(cols) >= 2:
                link = cols[1].find('a')
                snippet = cols[1].get_text(strip=True) if cols[1] else ''
                if link:
                    results.append({
                        'title': link.get_text(strip=True),
                        'url': link.get('href', ''),
                        'snippet': snippet[:300] if snippet else '',
                    })
    except Exception:
        pass
    return results

def _search_ddgs_lib(query, max_results=5):
    results = []
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                results.append({
                    'title': r.get('title', ''),
                    'url': r.get('href', ''),
                    'snippet': r.get('body', ''),
                })
    except Exception:
        pass
    return results

def search_web(query, max_results=10):
    """Search engines tried in sequence to avoid rate limiting."""
    all_results = []
    seen_urls = set()

    # Phase 1: Bing only (most reliable for Chinese content when cookies work)
    bing_results = _search_bing(query, max_results)
    if bing_results:
        logger.info(f"Bing returned {len(bing_results)} results")
        for r in bing_results:
            url = r.get('url', '')
            if url and url not in seen_urls:
                seen_urls.add(url)
                all_results.append(r)

    # Phase 2: DDG library as supplement (may be rate-limited)
    if len(all_results) < max_results:
        ddg_results = _search_ddgs_lib(query, 5)
        for r in ddg_results:
            url = r.get('url', '')
            if url and url not in seen_urls:
                seen_urls.add(url)
                all_results.append(r)

    # Phase 3: DDG lite/html (may also be rate-limited)
    if len(all_results) < 3:
        for fn, name in [(_search_ddg_lite, 'DDG-Lite'), (_search_ddg_html, 'DDG-HTML')]:
            if len(all_results) >= max_results:
                break
            try:
                results = fn(query, max_results)
                for r in results:
                    url = r.get('url', '')
                    if url and url not in seen_urls:
                        seen_urls.add(url)
                        all_results.append(r)
            except Exception:
                pass

    logger.info(f"Search '{query[:40]}': {len(all_results)} results")
    return all_results[:max_results]

# ============================================================
# Web Scraping
# ============================================================

def scrape_page(url, timeout=None):
    if timeout is None:
        timeout = Config.SCRAPE_TIMEOUT
    try:
        resp = requests.get(url, headers=_get_headers(), timeout=timeout,
                          allow_redirects=True, verify=True)
        resp.encoding = resp.apparent_encoding or 'utf-8'
        soup = BeautifulSoup(resp.text, 'lxml')

        meta = {}
        for tag in soup.find_all('meta'):
            prop = tag.get('property', tag.get('name', ''))
            content = tag.get('content', '')
            if prop and content:
                meta[prop.lower()] = content

        og_image = meta.get('og:image', '') or meta.get('twitter:image', '')

        images = []
        # Priority 1: content area images
        content_selectors = get_content_selectors()
        image_attrs = get_image_attrs()
        found_content = False
        for sel in content_selectors:
            container = soup.select_one(sel)
            if container:
                found_content = True
                for img in container.find_all('img'):
                    for attr in image_attrs:
                        src = img.get(attr)
                        if src:
                            break
                    if src:
                        full_url = urljoin(url, src)
                        if _filter_dorm_relevant(full_url):
                            images.append(full_url)
                if len(images) >= 8:
                    break

        # Priority 2: page-level images (if content selectors found nothing or too few)
        if len(images) < 3:
            for img in soup.find_all('img')[:get_scrape_config()['fallback_max_images']]:
                for attr in image_attrs:
                    src = img.get(attr)
                    if src:
                        break
                if src:
                    full_url = urljoin(url, src)
                    if _filter_dorm_relevant(full_url):
                        images.append(full_url)

        return {'url': url, 'og_image': og_image, 'images': list(dict.fromkeys(images))[:get_scrape_config()['max_total_images']]}
    except Exception:
        return {'url': url, 'error': 'failed'}

def extract_dorm_photos(search_results, university_name):
    """Extract relevant dorm photos from search result pages (primary image source)."""
    all_photos = []
    # Scrape top 5 results — some sites may be blocked (zhihu 403, CSDN 521)
    for result in search_results[:5]:
        url = result.get('url') or result.get('link', '')
        if not url or not url.startswith('http'):
            continue
        try:
            page_data = scrape_page(url, timeout=6)
            if page_data.get('error'):
                logger.debug(f"Scrape failed for {url[:60]}: {page_data['error']}")
                continue
            if page_data.get('og_image') and _filter_dorm_relevant(page_data['og_image']):
                all_photos.append(page_data['og_image'])
            for img in page_data.get('images', []):
                if img not in all_photos:
                    all_photos.append(img)
        except Exception:
            pass
    logger.info(f"Page-scraped photos: {len(all_photos)} for {university_name}")
    return list(dict.fromkeys(all_photos))[:15]

# ============================================================
# Geocoding
# ============================================================

def geocode_university(name, city='', province=''):
    local = find_university(name)
    if local and local.get('lat') and local.get('lng'):
        return {
            'lat': local['lat'], 'lng': local['lng'],
            'city': local.get('city', ''), 'province': local.get('province', ''),
            'district': local.get('district', ''),
        }

    query_parts = [name]
    if city:
        query_parts.append(city)
    if province:
        query_parts.append(province)

    try:
        geo_cfg = get_geocode_config()
        url = geo_cfg['nominatim_url']
        params = {'q': ' '.join(query_parts), 'format': 'json', 'limit': 3, 'accept-language': 'zh'}
        resp = requests.get(url, params=params, headers=_get_headers(), timeout=geo_cfg.get('nominatim_timeout', 5))
        data = resp.json()
        if data:
            best = data[0]
            return {
                'lat': float(best['lat']), 'lng': float(best['lon']),
                'city': best.get('display_name', '').split(',')[0] if best.get('display_name') else '',
                'province': '', 'district': '',
            }
    except Exception:
        pass
    return {'lat': None, 'lng': None, 'city': '', 'province': '', 'district': ''}

# ============================================================
# Subprocess image search (fresh process avoids DDG rate limit)
# ============================================================


# — Image filtering (rules loaded from data/filters.json) —

def _filter_dorm_relevant(url):
    """Check if an image URL is likely a dorm-related photo (not UI element)."""
    if not url or not url.startswith('http'):
        return False
    
    url_lower = url.lower()
    
    for noise in get_noise_domains():
        if noise in url_lower:
            return False
    
    for pattern in get_image_noise_patterns():
        if pattern in url_lower:
            return False
    
    filename = url_lower.rsplit('/', 1)[-1].split('?')[0].split('#')[0]
    
    if len(filename) < get_min_filename_length():
        return False
    
    # Must be an image or from an image-serving domain
    is_image = any(ext in filename for ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif'])
    is_image_cdn = any(domain in url_lower for domain in [
        'zhimg.com', 'sinaimg.cn', 'img-', '/image/', '/photo/', '/picture/',
        'pic', 'photo', 'image', 'upload', 'attachment',
    ])
    
    if not is_image and not is_image_cdn:
        return False
    
    # Positive signals: dorm-related keywords
    for kw in get_dorm_keywords():
        if kw.lower() in url_lower:
            return True
    
    # Heuristic: images with dimension hints are more likely real photos
    if re.search(r'[_-]\d{3,4}x\d{3,4}', url_lower):
        return True
    
    # Heuristic: images from edu.cn domains (university websites) are likely relevant
    if '.edu.cn' in url_lower:
        return True
    
    # Default: include if it passes all noise checks
    return True

def extract_dorm_photos(search_results, university_name):
    """Extract dorm photos from search result pages — PRIMARY image source.
    Pages that rank in text search for 'university + dorm' are the most
    likely to contain actual dorm photos."""
    all_photos = []
    seen_urls = set()
    
    # Scrape top results (知乎, 豆瓣, 学校官网, 新浪, etc.)
    for result in search_results[:get_scrape_config()['max_pages']]:
        url = result.get('url') or result.get('link', '')
        if not url or not url.startswith('http'):
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        
        try:
            page_data = scrape_page(url, timeout=get_scrape_config()['timeout'])
            
            # OG image (often the main article image)
            og = page_data.get('og_image', '')
            if og and _filter_dorm_relevant(og) and og not in all_photos:
                all_photos.append(og)
            
            # Content images
            for img in page_data.get('images', []):
                if img not in all_photos and _filter_dorm_relevant(img):
                    all_photos.append(img)
                    if len(all_photos) >= 12:
                        break
            
            if len(all_photos) >= 12:
                break
        except Exception:
            pass
    
    logger.info(f"Page-scraped photos: {len(all_photos)} for {university_name}")
    return list(dict.fromkeys(all_photos))[:15]

def _search_ddg_images_safe(university_name):
    """Search DDG images with the new ddgs library."""
    photos = []
    img_cfg = get_image_search_config()
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            for query_tpl in img_cfg['ddg_queries']:
                query = query_tpl.format(university=university_name)
                if len(photos) >= img_cfg['ddg_max_total']:
                    break
                try:
                    for r in ddgs.images(query, max_results=img_cfg['ddg_max_per_query']):
                        url = r.get('image', '') or r.get('thumbnail', '')
                        if url and _filter_dorm_relevant(url) and url not in photos:
                            photos.append(url)
                except Exception as inner_e:
                    logger.warning(f"DDG image query '{query}' failed: {type(inner_e).__name__}: {inner_e}")
                    continue
        logger.info(f"DDG images: {len(photos)} for {university_name}")
    except Exception as e:
        logger.warning(f"DDG image search init error: {type(e).__name__}: {e}")
    return photos

def _search_bing_images(university_name):
    """Bing image search — supplement with thumbnails as last resort."""
    photos = []
    img_cfg = get_image_search_config()
    try:
        session = requests.Session()
        session.headers.update(_get_headers_cfg('desktop'))

        for query_tpl in img_cfg['bing_queries']:
            query = query_tpl.format(university=university_name)
            if len(photos) >= 8:
                break
            try:
                url = f"https://www.bing.com/images/search?q={quote(query)}&first=1&setlang=zh-cn"
                resp = session.get(url, timeout=8)
                text = resp.text

                # Extract any murl/thumbnail URLs
                for pat in [
                    r'murl&quot;:&quot;(https?://[^&]+?)&quot;',
                    r'"murl"\s*:\s*"([^"]+)"',
                ]:
                    for m in re.findall(pat, text):
                        u = m.strip()
                        import html as _html
                        u = _html.unescape(u).replace('\\/', '/')
                        if u.startswith('http') and _filter_dorm_relevant(u) and u not in photos:
                            photos.append(u)

                # Bing thumbnails as last resort
                if len(photos) < 3:
                    soup = BeautifulSoup(text, 'lxml')
                    for img in soup.select('img.mimg')[:10]:
                        src = img.get('src') or img.get('data-src', '')
                        if src and 'bing.net/th' in src and src not in photos:
                            photos.append(src)
            except Exception:
                continue

        logger.info(f"Bing images: {len(photos)} for {university_name}")
    except Exception as e:
        logger.warning(f"Bing image search error: {e}")
    return photos

def search_dorm_images(university_name):
    """Multi-source image search: DDG (primary) + Bing (supplement)."""
    all_photos = []
    seen = set()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {
            executor.submit(_search_ddg_images_safe, university_name): 'ddg',
            executor.submit(_search_bing_images, university_name): 'bing',
        }
        for future in as_completed(futures, timeout=18):
            name = futures[future]
            try:
                results = future.result(timeout=12)
                for url in results:
                    if url not in seen:
                        seen.add(url)
                        all_photos.append(url)
            except Exception:
                pass

    logger.info(f"Total search engine images: {len(all_photos)} for {university_name}")
    return all_photos[:15]

# ============================================================
# AI Analysis
# ============================================================

def analyze_environment(university_name, location, dorm_info=''):
    if not Config.ANTHROPIC_API_KEY:
        return None
    try:
        from anthropic import Anthropic
        client = Anthropic(api_key=Config.ANTHROPIC_API_KEY)

        prompt = f"""你是一位中国大学校园环境分析专家。请分析以下大学的地理位置和校园生活环境。

大学名称：{university_name}
所在城市：{location.get('city', '未知')}
所在省份：{location.get('province', '未知')}

请从以下6个维度简要分析（每点2-3句话）：
1. 地理位置与环境
2. 交通便利性
3. 周边生活设施
4. 气候特点
5. 生活成本
6. 总体评价

最后加上："※ 以上分析由AI自动生成，仅供参考，实际情况请以官方信息和实地考察为准。"
"""

        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=800,
            temperature=0.5,
            messages=[{"role": "user", "content": prompt}]
        )
        return response.content[0].text
    except Exception:
        return None

# ============================================================
# Demo Data (templates in data/demo.json, logic in data_loader.py)
# ============================================================

def _generate_college_info(university_name, major=''):
    """薄封装：调用 data_loader 中的学院信息构建逻辑"""
    uni_data = find_university(university_name)
    return build_college_info(university_name, major, uni_data)

def _generate_demo_results(university_name, major=''):
    """薄封装：调用 data_loader 中的 demo 搜索结果构建逻辑"""
    uni_data = find_university(university_name)
    return build_demo_results(university_name, major, uni_data)

def summarize_results(search_results, university_name):
    parts = [r.get('snippet', '') for r in search_results[:5] if r.get('snippet')]
    return ' '.join(parts[:3]) if parts else ''

# ============================================================
# Routes
# ============================================================

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/universities')
def get_universities():
    return jsonify({'universities': [
        {'name': u['name'], 'province': u.get('province', ''), 'city': u.get('city', ''),
         'tags': u.get('tags', []), 'type': u.get('type', '')}
        for u in UNIVERSITIES
    ]})

# --- Suggest filter ---
def _is_school_name(name):
    if not name:
        return False
    if not any(name.endswith(suffix) for suffix in get_valid_suffixes()):
        return False
    if any(n in name for n in get_school_noise_words()):
        return False
    for uname in KNOWN_UNI_NAMES:
        if name.startswith(uname) and name != uname:
            rest = name[len(uname):]
            if any(kw in rest for kw in get_org_suffixes()):
                return False
            if len(rest) < 3:
                return False
            if any(n in rest for n in get_org_noise_words()):
                return False
            break
    if len(name) > 18:
        return False
    return True

@app.route('/api/suggest')
def suggest():
    q = request.args.get('q', '').strip()
    if not q or len(q) < 1:
        return jsonify({'suggestions': []})

    suggestions = []
    seen = set()

    q_lower = q.lower()
    for u in UNIVERSITIES:
        if q_lower in u['name'].lower() or q_lower in u.get('city', '').lower():
            if u['name'] not in seen:
                seen.add(u['name'])
                suggestions.append({
                    'name': u['name'], 'city': u.get('city', ''),
                    'province': u.get('province', ''), 'tags': u.get('tags', []),
                    'type': u.get('type', ''), 'source': 'db',
                })

    # Baidu suggest
    try:
        for suffix in ['大学', '学院']:
            url = f"https://www.baidu.com/sugrec?prod=pc&wd={quote(q + suffix)}"
            resp = requests.get(url, headers=_get_headers(), timeout=2)
            for item in resp.json().get('g', [])[:10]:
                name = item.get('q', '').strip()
                if _is_school_name(name) and name not in seen:
                    seen.add(name)
                    suggestions.append({
                        'name': name, 'city': '', 'province': '',
                        'tags': [], 'type': '', 'source': 'baidu',
                    })
    except Exception:
        pass

    # Bing suggest
    try:
        url = f"https://www.bing.com/osjson.aspx?query={quote(q + '大学')}"
        resp = requests.get(url, headers=_get_headers(), timeout=2)
        data = resp.json()
        for item in (data[1] if len(data) > 1 else [])[:10]:
            name = item.strip()
            if _is_school_name(name) and name not in seen:
                seen.add(name)
                suggestions.append({
                    'name': name, 'city': '', 'province': '',
                    'tags': [], 'type': '', 'source': 'bing',
                })
    except Exception:
        pass

    suggestions.sort(key=lambda x: (0 if x['source'] == 'db' else 1, x['name']))
    return jsonify({'suggestions': suggestions[:15]})

@app.route('/api/search', methods=['POST'])
def search():
    # Robust JSON parsing with explicit UTF-8 handling
    try:
        data = request.get_json(force=True, silent=True) or {}
    except Exception:
        try:
            import chardet
            raw = request.get_data()
            data = json.loads(raw.decode('utf-8'))
        except Exception:
            data = {}
    university = (data.get('university') or '').strip()
    major = (data.get('major') or '').strip()

    if not university:
        return jsonify({'error': '请输入院校名称'}), 400

    cache_key = hashlib.md5(f"{university}:{major}".encode()).hexdigest()
    cached = cache_get(cache_key)
    if cached:
        logger.info(f"Cache hit: {university}")
        return jsonify(cached)

    logger.info(f"Search: {university}" + (f" ({major})" if major else ""))

    # 1. Parallel web search
    query = f"{university} {major} 宿舍 环境" if major else f"{university} 宿舍 条件 环境"
    search_results = search_web(query, Config.SEARCH_MAX_RESULTS)
    is_demo = False

    # 2. Broader search only if first round got some results (engines are reachable)
    if 0 < len(search_results) < 3:
        extra = search_web(f"{university} 宿舍", 5)
        seen = {r.get('url') for r in search_results}
        for r in extra:
            if r.get('url') not in seen:
                search_results.append(r)

    # 3. Demo fallback OR use real results
    if not search_results or len(search_results) < 2:
        search_results = _generate_demo_results(university, major)
        is_demo = True
    # Force is_demo=False when we have 3+ real results
    if len(search_results) >= 3 and not is_demo:
        pass  # Real results, keep is_demo=False

    # 4. University DB lookup + geocode
    uni_data = find_university(university)
    location = geocode_university(
        university,
        city=uni_data.get('city', '') if uni_data else '',
        province=uni_data.get('province', '') if uni_data else ''
    )
    if uni_data and uni_data.get('lat'):
        location = {
            'lat': uni_data['lat'], 'lng': uni_data['lng'],
            'city': uni_data.get('city', ''), 'province': uni_data.get('province', ''),
            'district': uni_data.get('district', ''),
        }

    # 5. Summary
    summary = summarize_results(search_results, university)

    # 5.5 College info (if major provided)
    college_info = None
    if major:
        college_info = _generate_college_info(university, major)

    # 6. Photos — DDG images (primary) + page scrape fallback
    photos = _search_ddg_images_safe(university)
    if not photos:
        photos = extract_dorm_photos(search_results, university)
    
    # AI analysis
    ai_analysis = None
    if Config.ANTHROPIC_API_KEY:
        with ThreadPoolExecutor(max_workers=1) as executor:
            ai_future = executor.submit(analyze_environment, university, location, summary)
            try:
                ai_analysis = ai_future.result(timeout=10)
            except Exception:
                pass

    logger.info(f"Total photos: {len(photos)} for {university}")

    response_data = {
        'query': university,
        'major': major,
        'is_demo': is_demo,
        # Direct link to Bing image search for manual browsing
        'image_search_url': f'https://www.bing.com/images/search?q={quote(university + " 宿舍 实拍")}&setlang=zh-cn',
        'university': {
            'name': uni_data['name'] if uni_data else university,
            'province': location.get('province', uni_data.get('province', '') if uni_data else ''),
            'city': location.get('city', uni_data.get('city', '') if uni_data else ''),
            'district': location.get('district', uni_data.get('district', '') if uni_data else ''),
            'lat': location.get('lat'),
            'lng': location.get('lng'),
            'type': uni_data.get('type', '') if uni_data else '',
            'tags': uni_data.get('tags', []) if uni_data else [],
        },
        'college': college_info,
        'photos': photos,
        'search_results': search_results,
        'description': summary,
        'ai_analysis': ai_analysis,
        'searched_at': datetime.now().isoformat(),
        'disclaimer': (
            '本网站宿舍信息来源于互联网公开搜索结果，仅供参考。'
            'AI分析由大语言模型自动生成，可能存在偏差。'
            '宿舍条件可能随年份、校区、楼栋不同而有所差异，请以院校官方信息为准。'
            '使用本网站即表示您已阅读并理解以上声明。'
        ),
    }

    cache_set(cache_key, response_data)
    return jsonify(response_data)

@app.route('/api/analyze', methods=['POST'])
def analyze():
    data = request.get_json() or {}
    university = data.get('university', '').strip()
    location = data.get('location', {})
    dorm_info = data.get('dorm_info', '')
    if not university:
        return jsonify({'error': '请输入院校名称'}), 400
    return jsonify({'analysis': analyze_environment(university, location, dorm_info)})

@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Not found'}), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'Internal server error'}), 500

# --- Main ---
if __name__ == '__main__':
    logger.info("=" * 50)
    logger.info(f"院校宿舍查询系统 -> http://{Config.FLASK_HOST}:{Config.FLASK_PORT}")
    logger.info(f"AI分析: {'已配置' if Config.ANTHROPIC_API_KEY else '未配置'}")
    logger.info(f"院校库: {len(UNIVERSITIES)} 所")
    logger.info("=" * 50)
    app.run(host=Config.FLASK_HOST, port=Config.FLASK_PORT, debug=Config.FLASK_DEBUG)
