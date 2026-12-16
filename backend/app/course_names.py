"""Conservative course-name aliases for suggestions and catalogue recall, never identity matching."""
import re

COURSE_NAMES={
    '高等数学':('高数',), '线性代数':('线代',), '概率论与数理统计':('概率论','概率统计','概统'),
    '大学英语':('大英',), '大学物理':('大物',), '数学分析':('数分',),
    '计算机网络':('计网',), '操作系统':('OS',), '数据结构':('数据结构与算法',),
    '数据库系统概论':('数据库','数据库概论'), '数据库原理':('数据库',),
    '计算机组成原理':('计组','组成原理'), '编译原理':('编译',),
    '思想道德与法治':('思修',), '马克思主义基本原理':('马原',),
}


def normalized_name(value):
    """Normalize value's spacing/case for name recall; return a string without inferring course equivalence."""
    return re.sub(r'[\s·—_（）()]','',value).casefold()


def name_options(query):
    """Return at most eight canonical suggestions for query, including ambiguous aliases as separate choices."""
    q=normalized_name(query)
    if not q:
        return []
    return [name for name,aliases in COURSE_NAMES.items()
            if any(q in normalized_name(term) for term in (name,*aliases))][:8]


def search_terms(query):
    """Expand query with exact known aliases for catalogue recall; return bounded terms, never auto-link courses."""
    q=normalized_name(query)
    return list(dict.fromkeys([query.strip(),*[term for name,aliases in COURSE_NAMES.items()
        if q and q in [normalized_name(v) for v in (name,*aliases)] for term in (name,*aliases)]]))
