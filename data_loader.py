"""
数据加载模块 —— 从 data/ 目录加载所有配置和模板数据
所有写死的数据集中在这里管理，与业务逻辑完全分离
"""
import json
import os
from urllib.parse import quote

_DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')
_cache = {}

def _load_json(filename):
    """加载 JSON 数据文件（带缓存）"""
    if filename not in _cache:
        filepath = os.path.join(_DATA_DIR, filename)
        with open(filepath, 'r', encoding='utf-8') as f:
            _cache[filename] = json.load(f)
    return _cache[filename]

# ============================================================
# 1. 图片过滤规则
# ============================================================
def get_image_filters():
    """返回图片过滤相关配置"""
    return _load_json('filters.json')['image']

def get_dorm_keywords():
    return get_image_filters()['dorm_keywords']

def get_image_noise_patterns():
    return get_image_filters()['noise_patterns']

def get_noise_domains():
    return get_image_filters()['noise_domains']

def get_min_filename_length():
    return get_image_filters()['min_filename_length']

def get_content_selectors():
    return get_image_filters()['content_selectors']

def get_image_attrs():
    return get_image_filters()['image_attrs']

# ============================================================
# 2. 校名过滤规则
# ============================================================
def get_school_name_filters():
    """返回校名校验相关配置"""
    return _load_json('filters.json')['school_name']

def get_valid_suffixes():
    return get_school_name_filters()['valid_suffixes']

def get_school_noise_words():
    return get_school_name_filters()['noise_words']

def get_org_suffixes():
    return get_school_name_filters()['org_suffixes']

def get_org_noise_words():
    return get_school_name_filters()['org_noise_words']

# ============================================================
# 3. 搜索引擎配置
# ============================================================
def get_search_config():
    """返回搜索引擎相关配置"""
    return _load_json('search.json')

def get_headers(device='desktop'):
    return get_search_config()['headers'][device]

def get_engine_config(engine_name):
    return get_search_config()['engines'][engine_name]

def get_image_search_config():
    return get_search_config()['images']

def get_scrape_config():
    return get_search_config()['scrape']

def get_geocode_config():
    return get_search_config()['geocode']

# ============================================================
# 4. Demo 展示数据（模板驱动）
# ============================================================
def get_demo_data():
    """返回 demo 展示数据"""
    return _load_json('demo.json')

def get_college_mapping():
    return get_demo_data()['college_mapping']

def get_demo_templates():
    return get_demo_data()['search_templates']

def get_major_template():
    return get_demo_data()['major_template']


def resolve_college_name(major):
    """根据专业关键词匹配学院名称"""
    if not major:
        return None
    mapping = get_college_mapping()
    for keyword, college_name in mapping.items():
        if keyword in major:
            return college_name
    return f'{major}系'


def build_demo_results(university_name, major, uni_data):
    """构建 demo 搜索结果列表（纯数据操作，无副作用）"""
    from urllib.parse import quote as url_quote

    city = uni_data.get('city', '') if uni_data else ''
    province = uni_data.get('province', '') if uni_data else ''
    uni_type = uni_data.get('type', '') if uni_data else ''

    location = f'{province}{city}' if (province or city) else '主校区'
    type_str = f'{uni_type}院校' if uni_type else '高校'
    uni_encoded = url_quote(university_name + '宿舍')

    templates = get_demo_templates()
    results = []

    for tpl in templates:
        results.append({
            'title': tpl['title_template'].format(
                university=university_name, location=location, type=type_str,
                city=city, province=province
            ),
            'url': tpl['url_template'].format(
                university=university_name, location=location, type=type_str,
                city=city, province=province,
                university_encoded=url_quote(university_name)
            ),
            'snippet': tpl['snippet_template'].format(
                university=university_name, location=location, type=type_str,
                city=city, province=province
            ),
        })

    # 如果指定了专业，在最前面插入专业相关模板
    if major:
        mt = get_major_template()
        results.insert(0, {
            'title': mt['title_template'].format(
                university=university_name, major=major, location=location, type=type_str,
                city=city, province=province
            ),
            'url': mt['url_template'].format(
                university=university_name, major=major, location=location, type=type_str,
                city=city, province=province,
                university_encoded=url_quote(university_name),
                major_encoded=url_quote(major)
            ),
            'snippet': mt['snippet_template'].format(
                university=university_name, major=major, location=location, type=type_str,
                city=city, province=province
            ),
        })

    return results


def build_college_info(university_name, major, uni_data):
    """根据专业关键词匹配学院信息"""
    if not major:
        return None

    college_name = resolve_college_name(major)

    city = uni_data.get('city', '') if uni_data else ''
    province = uni_data.get('province', '') if uni_data else ''

    lat = (uni_data.get('lat') or 0) + 0.002
    lng = (uni_data.get('lng') or 0) + 0.001

    return {
        'name': college_name,
        'location': f'{province}{city}校区' if (province or city) else '主校区',
        'lat': lat if lat else None,
        'lng': lng if lng else None,
    }
