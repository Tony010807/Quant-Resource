"""Wind 表索引和字段字典。

table_index() 校验并缓存 wind_table_index.md，供量化和补选表使用。
get_dictionary() 在进程内解析 wind_table_fields.md，供候选表字段提取与校验使用。
关键词检索和自动纠正是独立工具，主流程严格校验模型返回的物理名称。
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ============================================================================
# 路径
# ============================================================================

DATA_DICT_PATH = Path(__file__).with_name("wind_table_fields.md")

# ============================================================================
# 常见错误字段名 → 正确字段名映射（人工维护的已知修正）
# ============================================================================

KNOWN_CORRECTIONS = {
    # PB 字段
    's_val_pb': 's_val_pb_new',          # PB在衍生指标表叫 s_val_pb_new
    # 财务字段表名混淆
    'asharefinancialderivative': 'ashareeodderivativeindicator',  # 净利TTM/营收TTM实际在衍生指标表
    # 共识预测表字段
    'trade_dt': 'est_dt',                # 共识预测表的日期字段是 est_dt
    # EPS字段
    's_fa_eps_ttm': 's_fa_eps_basic',    # EPS_TTM在 asharefinancialindicator 叫 s_fa_eps_basic
    # 净利润TTM（as 申报字段 → 实际字段）
    's_fa_net_profit_ttm': 'net_profit_parent_comp_ttm',  # 在衍生指标表
    's_fa_operate_income': 'oper_rev_ttm',                 # 营收字段
    's_fa_oper_rev_ttm': 'oper_rev_ttm',                   # 营收TTM
    # 行业分类
    'ashareswindustriesclass': 'ashareswindustriesclass',
    # 复权因子
    's_dq_adjfactor': 's_dq_adjfactor',
}


# ============================================================================
# 字段字典查询引擎
# ============================================================================

class FieldDictionary:
    """
    字段字典查询引擎

    从 数据字典_A股数据库.md 解析构建完整的可搜索索引。
    支持正向（表→字段）、反向（字段→表）、关键词搜索。
    """

    def __init__(self, dict_path: Optional[Path] = None):
        """加载指定路径或默认路径下的 Wind 数据字典并建立检索索引。"""
        self.dict_path = dict_path or DATA_DICT_PATH

        # 正向索引: table_lower → {field_lower → FieldInfo}
        self.table_fields: Dict[str, Dict[str, 'FieldInfo']] = {}

        # 反向索引: field_lower → [(table, FieldInfo)]
        self.field_index: Dict[str, List[Tuple[str, 'FieldInfo']]] = {}

        # 中文关键词索引: keyword → [(table, field, FieldInfo)]
        self.keyword_index: Dict[str, List[Tuple[str, str, 'FieldInfo']]] = {}

        self._load()

    # ------------------------------------------------------------------
    # 解析
    # ------------------------------------------------------------------

    def _load(self):
        """加载并解析数据字典"""
        self.table_descriptions = {}
        table = None
        content = self.dict_path.read_text(encoding="utf-8-sig")
        for line in content.splitlines():
            header = re.match(r"### \d+\. `(\w+)`\s*-\s*(.+)", line)
            if header:
                table, description = header.groups()
                self.table_descriptions.setdefault(table, description)
                continue
            field = re.match(r"\|\s*`(\w+)`\s*\|\s*([^|]+)\|\s*([^|]+)", line)
            if table and field:
                name, dtype, description = (part.strip() for part in field.groups())
                self._add_to_index(table, name, FieldInfo(table, name, description, dtype, description))
        if not self.table_fields:
            raise ValueError("Wind 数据字典未包含可解析的表。")

    def _add_to_index(self, table: str, field: str, info: 'FieldInfo'):
        """添加到各索引"""
        tbl_low = table.lower()
        fld_low = field.lower()

        # 正向索引
        self.table_fields.setdefault(tbl_low, {})[fld_low] = info

        # 反向索引
        self.field_index.setdefault(fld_low, []).append((tbl_low, info))

        # 中文关键词索引：拆分成单词
        # 中文名："收盘价(元)" → 关键词 ["收盘价", "收盘", "盘价"]
        cname = info.chinese_name
        # 提取中文和英文部分
        words = re.findall(r'[一-鿿]+', cname)
        for w in words:
            self.keyword_index.setdefault(w, []).append((tbl_low, fld_low, info))
            # 也索引子短语（2字以上）
            if len(w) >= 4:
                for start in range(len(w) - 1):
                    sub = w[start:start+2]
                    if len(sub) >= 2:
                        self.keyword_index.setdefault(sub, []).append((tbl_low, fld_low, info))

        # 描述中的关键词
        desc_words = re.findall(r'[一-鿿]+', info.description)
        for w in desc_words:
            if len(w) >= 2 and w not in self.keyword_index:
                self.keyword_index.setdefault(w, []).append((tbl_low, fld_low, info))

    # ------------------------------------------------------------------
    # 查询接口
    # ------------------------------------------------------------------

    def validate_field(self, table: str, field: str) -> dict:
        """
        验证字段是否存在

        Parameters:
        -----------
        table: 表名（不区分大小写）
        field: 字段名（不区分大小写）

        Returns:
        --------
        dict: {
            'valid': bool,
            'table': str,
            'field': str,
            'chinese_name': str,
            'field_type': str,
            'description': str,
            'source': str,  # 'dict' / 'not_found'
        }
        """
        tbl_low = table.lower()
        fld_low = field.lower()

        if tbl_low in self.table_fields and fld_low in self.table_fields[tbl_low]:
            info = self.table_fields[tbl_low][fld_low]
            return {
                'valid': True,
                'table': info.table,
                'field': info.field,
                'chinese_name': info.chinese_name,
                'field_type': info.field_type,
                'description': info.description,
                'source': 'dict',
            }

        # 跨表搜索：该字段名在其他表中是否存在？
        if fld_low in self.field_index:
            alternatives = []
            for other_tbl, info in self.field_index[fld_low]:
                if other_tbl != tbl_low:
                    alternatives.append({
                        'table': info.table,
                        'field': info.field,
                        'chinese_name': info.chinese_name,
                    })
            return {
                'valid': False,
                'table': tbl_low,
                'field': fld_low,
                'chinese_name': '',
                'field_type': '',
                'description': '',
                'source': 'table_not_found' if tbl_low not in self.table_fields else 'field_not_found',
                'alternatives_in_other_tables': alternatives,
            }

        return {
            'valid': False,
            'table': tbl_low,
            'field': fld_low,
            'chinese_name': '',
            'field_type': '',
            'description': '',
            'source': 'not_found',
            'alternatives_in_other_tables': [],
        }

    def list_table_fields(self, table: str) -> List[dict]:
        """列出某个表的所有字段"""
        tbl_low = table.lower()
        if tbl_low not in self.table_fields:
            return []
        return [
            {
                'field': info.field,
                'chinese_name': info.chinese_name,
                'field_type': info.field_type,
            }
            for info in self.table_fields[tbl_low].values()
        ]

    def search_by_keyword(self, keyword: str, top_n: int = 10) -> List[dict]:
        """
        按中文关键词搜索字段（核心功能）

        搜索范围: 字段中文名、字段释义
        评分: 关键词出现在中文名 > 出现在释义

        Parameters:
        -----------
        keyword: 中文关键词，如 "收盘价"、"股东"、"PE"
        top_n: 返回最多条数

        Returns:
        --------
        list[dict]: [
            {
                'table': str, 'field': str,
                'chinese_name': str, 'field_type': str,
                'description': str,
                'score': int,    # 匹配得分
                'match_type': str,  # 'chinese_name_exact' / 'chinese_name_contains' / 'description'
            }
        ]
        """
        # 提取纯中文部分（处理"净利润TTM"→"净利润"这类混合关键词）
        cn_only = ''.join(re.findall(r'[一-鿿]+', keyword))

        # 先查精确匹配
        exact_key = keyword.strip()
        candidates = {}
        seen = set()

        def _add_candidate(tbl, fld, info, score, match_type):
            """按表名和字段名去重，记录候选字段的匹配类型和得分。"""
            key = (tbl, fld)
            if key in seen:
                return
            seen.add(key)
            candidates[key] = {
                'table': info.table,
                'field': info.field,
                'chinese_name': info.chinese_name,
                'field_type': info.field_type,
                'description': info.description[:80],
                'score': score,
                'match_type': match_type,
            }

        # 1) 中文名精确匹配
        if exact_key in self.keyword_index:
            for tbl, fld, info in self.keyword_index[exact_key]:
                _add_candidate(tbl, fld, info, 100, 'chinese_name_exact')

        # 2) 中文名包含匹配
        for w, entries in self.keyword_index.items():
            if exact_key in w and len(w) > len(exact_key):
                for tbl, fld, info in entries:
                    _add_candidate(tbl, fld, info, 80, 'chinese_name_contains')

        # 3) 字段名近似搜索（针对已知的简写）
        fld_upper = keyword.upper().replace(' ', '_')
        for fld_low, entries in self.field_index.items():
            if fld_upper.lower() in fld_low or fld_low in fld_upper.lower():
                for tbl, info in entries:
                    _add_candidate(tbl, info.field, info, 60, 'field_name_similar')

        # 4) 若关键词含中英文混合，用纯中文部分再搜一次
        if cn_only and cn_only != exact_key:
            for w, entries in self.keyword_index.items():
                if cn_only in w:
                    for tbl, fld, info in entries:
                        _add_candidate(tbl, fld, info, 70, 'chinese_partial')

        # 按得分排序
        sorted_results = sorted(candidates.values(), key=lambda x: -x['score'])
        return sorted_results[:top_n]

    def search_field_by_name(self, field_name: str) -> List[dict]:
        """
        按字段名全局搜索（不限表）

        Parameters:
        -----------
        field_name: 字段名，如 's_dq_close'

        Returns:
        --------
        list[dict]: 匹配的字段信息列表
        """
        fld_low = field_name.lower()
        results = []
        if fld_low in self.field_index:
            for _, info in self.field_index[fld_low]:
                results.append({
                    'table': info.table,
                    'field': info.field,
                    'chinese_name': info.chinese_name,
                    'field_type': info.field_type,
                    'description': info.description[:80],
                })
        return results

    def search_candidates(self, desc: str, top_n: int = 10) -> List[dict]:
        """
        给定中文描述，返回候选(表,字段)列表供 AI 判别

        综合字段中文名搜索 + 字段名搜索，自动用递进子串扩大搜索。
        保证跨表覆盖（每表最多3条），确保 AI 能看到多种候选。

        Parameters:
        -----------
        desc: 中文描述，如"预约披露日期"、"流通市值"
        top_n: 返回最多条数（默认10）

        Returns:
        --------
        list[dict]: [{ 'table', 'field', 'chinese_name', 'table_module',
                       'match_type', 'score', 'usage' }]
        """
        candidates = {}
        seen = set()

        def _add(r, match_type: str, score: int):
            """将尚未收录的检索结果加入候选集合，附上描述摘要、匹配类型和得分。"""
            key = (r['table'], r['field'])
            if key in seen:
                return
            seen.add(key)
            desc_text = r.get('description', '')[:60]
            candidates[key] = {
                'table': r['table'],
                'field': r['field'],
                'chinese_name': r.get('chinese_name', ''),
                'table_module': self._get_table_module(r['table']),
                'match_type': match_type,
                'score': score,
                'usage': desc_text,
            }

        # 搜索关键词：全词 + 递进子串（最多前6字） + 2字词片段
        search_keys = [desc]
        cn_chars = re.findall(r'[一-鿿]+', desc)
        if cn_chars:
            full_cn = ''.join(cn_chars)
            for start in range(1, min(len(full_cn), 6)):
                sub = full_cn[start:]
                if len(sub) >= 2 and sub != full_cn and sub not in search_keys:
                    search_keys.append(sub)
            if len(full_cn) >= 4:
                for i in range(len(full_cn) - 1):
                    bg = full_cn[i:i+2]
                    if len(bg) == 2 and bg not in search_keys:
                        search_keys.append(bg)

        for key in search_keys:
            kw_results = self.search_by_keyword(key, top_n=top_n * 2)
            for r in kw_results:
                score = r.get('score', 50)
                if len(key) <= 2:
                    score = max(score - 20, 20)
                _add(r, r.get('match_type', 'keyword'), score)

            field_results = self.search_field_by_name(key)
            for r in field_results:
                _add(r, 'field_name', 50)

        # 去重：每表最多3条，保留得分最高的
        tbl_groups = {}
        for k, v in list(candidates.items()):
            tbl = v['table']
            tbl_groups.setdefault(tbl, []).append((k, v['score']))
        tkeys_to_drop = set()
        for tbl, items in tbl_groups.items():
            if len(items) > 3:
                items.sort(key=lambda x: -x[1])
                for k, _ in items[3:]:
                    tkeys_to_drop.add(k)
                    del candidates[k]

        sorted_results = sorted(candidates.values(), key=lambda x: -x['score'])
        return sorted_results[:top_n]

    def _get_table_module(self, table: str) -> str:
        """获取表的所属模块（从字典解析的缓存中查找）"""
        tbl_low = table.lower()
        # 从 cache_模块名映射中查找
        module_map = {
            'ashareeodprices': '中国A股-行情交易数据',
            'ashareeodderivativeindicator': '中国A股-行情衍生数据',
            'asharemonthlyyield': '中国A股-行情衍生数据',
            'asharedescription': '中国A股-基础信息',
            'ashareswindustriesclass': '中国A股-第三方申万数据',
            'ashareholder': '中国A股-股东数据',
            'ashareholdernumber': '中国A股-股东数据',
            'asharemoneyflow': '中国A股-资金流数据',
            'asharefinancialindicator': '中国A股-财务数据',
            'ashareissuingdatepredict': '中国A股-财务数据',
            'ashareeventdateinformation': '中国A股-权益数据',
            'ashareprofitnotice': '中国A股-重大事件',
            'ashareconsensusrollingdata': '中国A股-万得一致预测',
        }
        return module_map.get(tbl_low, '')

    def auto_correct(self, table: str, field: str, desc: str = '') -> Optional[dict]:
        """
        自动修正字段名

        修正策略:
          1. 查 KNOWN_CORRECTIONS 映射表
          2. 查字典中是否存在
          3. 按中文描述搜索推荐

        Parameters:
        -----------
        table: 原始表名
        field: 原始字段名
        desc: 中文描述（来自研报）

        Returns:
        --------
        dict or None: {'table': str, 'field': str, 'confidence': str} 或 None
        """
        # 策略1: 已知修正映射
        fld_low = field.lower()
        if fld_low in KNOWN_CORRECTIONS:
            corrected = KNOWN_CORRECTIONS[fld_low]
            # 验证修正后的字段存在
            if self.validate_field(table, corrected)['valid']:
                return {'table': table, 'field': corrected, 'confidence': 'high',
                        'reason': f'KNOWN_CORRECTIONS: {field} → {corrected}'}

        # 策略2: 如果表名本身是错的，修正表名
        tbl_low = table.lower()
        if tbl_low in KNOWN_CORRECTIONS:
            corrected_tbl = KNOWN_CORRECTIONS[tbl_low]
            # 先查原字段在新表中是否存在
            if self.validate_field(corrected_tbl, field)['valid']:
                return {'table': corrected_tbl, 'field': field, 'confidence': 'high',
                        'reason': f'表名修正: {table} → {corrected_tbl}'}

        # 策略3: 按中文描述搜索推荐
        if desc:
            suggestions = self.search_by_keyword(desc, top_n=3)
            if suggestions:
                s = suggestions[0]
                return {
                    'table': s['table'],
                    'field': s['field'],
                    'confidence': 'medium' if s['score'] >= 80 else 'low',
                    'reason': f'关键词"{desc}"匹配到 {s["table"]}.{s["field"]}（{s["chinese_name"]}）',
                }

        return None

    def batch_validate(self, fields: List[dict]) -> List[dict]:
        """
        批量验证字段，尝试自动修正不存在的字段

        Parameters:
        -----------
        fields: [{'desc': str, 'table': str, 'field': str, 'chinese_name': str}]

        Returns:
        --------
        list[dict]: 每个字段的验证结果（含修正信息）
        """
        results = []
        for item in fields:
            desc = item.get('desc', '')
            table = item.get('table', '')
            field = item.get('field', '')
            chinese_name = item.get('chinese_name', '')

            result = self.validate_field(table, field)

            if result['valid']:
                results.append({
                    'desc': desc,
                    'table': table,
                    'field': field,
                    'chinese_name': result.get('chinese_name', chinese_name),
                    'valid': True,
                    'status': '[OK]',
                    'correction': None,
                })
            else:
                # 尝试自动修正
                correction = self.auto_correct(table, field, desc or chinese_name)
                results.append({
                    'desc': desc,
                    'table': table,
                    'field': field,
                    'chinese_name': chinese_name,
                    'valid': False,
                    'status': '[WARN]',
                    'correction': correction,
                    'alternatives': self.search_by_keyword(desc or chinese_name, top_n=5) if (desc or chinese_name) else [],
                })

        return results

    def generate_validation_markdown(self, fields: List[dict]) -> str:
        """
        生成字段验证报告（Markdown 格式）

        Parameters:
        -----------
        fields: [{'desc': ..., 'table': ..., 'field': ..., 'chinese_name': ...}]

        Returns:
        --------
        str: Markdown 验证报告
        """
        results = self.batch_validate(fields)

        lines = [
            "# 数据源字段验证报告",
            "",
            f"**字典文件**: {self.dict_path.name}",
            f"**已索引表数**: {len(self.table_fields)}",
            f"**已索引字段数**: {sum(len(fs) for fs in self.table_fields.values())}",
            "",
            "| # | 数据项 | 表名 | 字段名 | 状态 | 中文名 | 修正建议 |",
            "|---|--------|------|--------|------|--------|----------|",
        ]

        ok_count = 0
        warn_count = 0

        for i, r in enumerate(results, 1):
            status = r['status']
            if r['valid']:
                ok_count += 1
            else:
                warn_count += 1

            correction_text = ''
            if r.get('correction'):
                c = r['correction']
                correction_text = f"建议: `{c['table']}.{c['field']}` ({c['confidence']})"
            elif r.get('alternatives'):
                alts = r['alternatives'][:2]
                alt_texts = [f"`{a['table']}.{a['field']}`({a['chinese_name']})" for a in alts]
                correction_text = '候选: ' + '; '.join(alt_texts)

            lines.append(
                f"| {i} | {r['desc']} | `{r['table']}` | `{r['field']}` | "
                f"{status} | {r['chinese_name']} | {correction_text} |"
            )

        lines.extend([
            "",
            "## 汇总",
            f"- [OK] 验证通过: {ok_count}",
            f"- [WARN] 待确认: {warn_count}",
            "",
        ])

        if warn_count > 0:
            lines.append("> ⚠️ 部分字段未通过验证，已自动搜索候选字段。请确认后修正 config.yaml。")

        return '\n'.join(lines)


# ============================================================================
# 数据结构
# ============================================================================

class FieldInfo:
    """单字段信息"""
    __slots__ = ('table', 'field', 'chinese_name', 'field_type', 'description')

    def __init__(self, table: str, field: str, chinese_name: str,
                 field_type: str, description: str):
        """保存字段所属表、字段名、中文名称、类型和说明。"""
        self.table = table
        self.field = field
        self.chinese_name = chinese_name
        self.field_type = field_type
        self.description = description

    def __repr__(self):
        """用表名和字段名生成便于调试的字段标识。"""
        return f'<FieldInfo {self.table}.{self.field} [{self.chinese_name}]>'


# ============================================================================
# 便捷函数（单例模式 — 复用同一个实例）
# ============================================================================

_dictionary_instance: Optional[FieldDictionary] = None


def get_dictionary() -> FieldDictionary:
    """获取全局单例（避免重复解析）"""
    global _dictionary_instance
    if _dictionary_instance is None:
        _dictionary_instance = FieldDictionary()
    return _dictionary_instance


@lru_cache(maxsize=1)
def table_index():
    """读取表级索引。在进程首次使用时核对表名和字段数量。"""
    text = DATA_DICT_PATH.with_name("wind_table_index.md").read_text(encoding="utf-8-sig")
    dictionary = get_dictionary()
    counts = {}
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not cells[0].startswith("`"):
            continue
        table = cells[0].strip("`")
        if len(cells) != 4 or table in counts or not cells[2].isdigit():
            raise ValueError(f"Wind 表索引格式错误或重复：{line}")
        counts[table] = int(cells[2])
    actual = {t: len(dictionary.table_fields[t.lower()]) for t in dictionary.table_descriptions}
    mismatch = sorted(t for t in counts.keys() | actual.keys() if counts.get(t) != actual.get(t))
    if mismatch:
        raise ValueError("Wind 索引与字段字典的表名或字段数不符：" + "、".join(mismatch))
    return text


def candidate_names(candidates):
    """校验模型返回的每因子候选表，保留字典原始大小写。"""
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("candidate_tables 必须是非空数组")
    names = []
    for item in candidates:
        if not isinstance(item, dict) or set(item) != {"table", "requirements"}:
            raise ValueError("每张候选表只需提供 table 和 requirements")
        table, needs = item["table"], item["requirements"]
        if (not isinstance(table, str) or table == "AShareCalendar" or table in names
                or table not in get_dictionary().table_descriptions):
            raise ValueError(f"无效或重复的 Wind 候选表：{table}")
        if not isinstance(needs, list) or not needs or not all(isinstance(v, str) and v.strip() for v in needs):
            raise ValueError(f"{table} 的 requirements 必须为非空字符串数组")
        names.append(table)
    return names


def validate_field(table: str, field: str) -> dict:
    """便捷函数：验证单个字段"""
    return get_dictionary().validate_field(table, field)


def search_by_keyword(keyword: str) -> List[dict]:
    """便捷函数：按关键词搜索"""
    return get_dictionary().search_by_keyword(keyword)


def batch_validate(fields: List[dict]) -> List[dict]:
    """便捷函数：批量验证"""
    return get_dictionary().batch_validate(fields)


def generate_validation_report(fields: List[dict]) -> str:
    """便捷函数：生成验证报告"""
    return get_dictionary().generate_validation_markdown(fields)


def search_candidates(desc: str, top_n: int = 5) -> List[dict]:
    """便捷函数：搜索候选表/字段（供 report-parser 调用）"""
    return get_dictionary().search_candidates(desc, top_n=top_n)
