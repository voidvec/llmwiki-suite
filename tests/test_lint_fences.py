"""代码围栏配平检查（lint 第 4 检）的单元测试。

背景：未闭合的围栏会让渲染与索引把后文整段吞成代码块——正文从检索里消失、
`[[wikilink]]` 不再被链接检查覆盖，而且**不报错**。KB 侧曾手工修过三篇（704f560），
本检查把「靠人眼发现」变成 lint 的 error。

运行前提：与 test_core.py 一致，基于**已安装的 llmwiki 包**。
"""

from pathlib import Path

import pytest

from llmwiki import kb_core, lint


class TestFindUnclosedFence:
    def test_balanced_pair(self):
        assert kb_core.find_unclosed_fence("a\n```py\nx = 1\n```\nb") is None

    def test_unclosed_reports_char_len_and_line(self):
        body = "标题\n\n```mermaid\nflowchart TB\n"
        assert kb_core.find_unclosed_fence(body) == ("`", 3, 3)

    def test_no_fence_at_all(self):
        assert kb_core.find_unclosed_fence("只有正文和 `行内码`") is None

    def test_four_backtick_block_swallows_inner_triple(self):
        """4 反引号块里的 ``` 是代码内容，不能拿去配平外层。"""
        body = "````md\n```py\nx = 1\n```\n````\n"
        assert kb_core.find_unclosed_fence(body) is None

    def test_longer_closer_is_valid(self):
        assert kb_core.find_unclosed_fence("```\nx\n`````\n") is None

    def test_shorter_closer_does_not_close(self):
        """闭围栏长度不得短于开围栏——````` 开、``` 闭不算闭合。"""
        assert kb_core.find_unclosed_fence("`````\nx\n```\n") == ("`", 5, 1)

    def test_closer_with_info_string_does_not_close(self):
        """闭围栏不能带 info：``` foo 仍是代码内容。"""
        assert kb_core.find_unclosed_fence("```\nx\n``` foo\n") == ("`", 3, 1)

    def test_tilde_closer_does_not_close_backtick_fence(self):
        assert kb_core.find_unclosed_fence("```\nx\n~~~\n") == ("`", 3, 1)

    def test_tilde_fence_pairs_with_tilde(self):
        assert kb_core.find_unclosed_fence("~~~sh\nls\n~~~\n") is None

    def test_info_string_with_backtick_is_not_an_opener(self):
        """反引号围栏的 info 里不能含反引号——那是行内码，不是围栏。"""
        assert kb_core.find_unclosed_fence("``` ```\n正文\n") is None

    def test_blockquote_prefixed_fences_pair(self):
        body = "> ```\n> code\n> ```\n"
        assert kb_core.find_unclosed_fence(body) is None

    def test_indented_fences_pair(self):
        """缩进容忍度与 CODE_FENCE_RE 一致（不限缩进），列表项里的围栏也算围栏。"""
        body = "- 项\n\n    ```bash\n    ls\n    ```\n"
        assert kb_core.find_unclosed_fence(body) is None

    def test_indented_unclosed_is_reported(self):
        body = "- 项\n\n    ```bash\n    ls\n"
        assert kb_core.find_unclosed_fence(body) == ("`", 3, 3)

    def test_empty_body(self):
        assert kb_core.find_unclosed_fence("") is None
        assert kb_core.find_unclosed_fence(None) is None


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


FM = ("---\ntitle: \"t\"\ndescription: \"d\"\ntags: [x]\n"
      "difficulty: intermediate\ncategories: [知识库规范]\n---\n\n")


class TestLintFileFenceRule:
    def _issues(self, tmp_path, name, text):
        _write(tmp_path, name, text)
        index = kb_core.build_link_index(str(tmp_path), set())
        return lint.lint_file(name, index, {"知识库规范"}, str(tmp_path))

    def test_unclosed_fence_is_error(self, tmp_path):
        issues = self._issues(tmp_path, "a.md", FM + "# t\n\n```mermaid\nflowchart TB\n")
        hit = [i for i in issues if i["rule"] == "fence.unclosed"]
        assert len(hit) == 1
        assert hit[0]["level"] == "error"
        assert "第 3 行" in hit[0]["detail"]

    def test_balanced_fence_no_issue(self, tmp_path):
        issues = self._issues(tmp_path, "b.md", FM + "# t\n\n```py\nx = 1\n```\n")
        assert [i for i in issues if i["rule"] == "fence.unclosed"] == []

    def test_fence_issue_survives_missing_frontmatter(self, tmp_path):
        """缺 frontmatter 会提前返回，但渲染级缺陷不能跟着被吞掉。"""
        issues = self._issues(tmp_path, "c.md", "# t\n\n```\n未闭合\n")
        rules = {i["rule"] for i in issues}
        assert "fence.unclosed" in rules and "fm.missing" in rules

    def test_vendored_file_downgrades_to_warning(self, tmp_path):
        """上游仓库元数据不改写，报 error 只会逼人去改第三方文件。"""
        issues = self._issues(tmp_path, "CHANGELOG.md", "# 变更\n\n```\n未闭合\n")
        hit = [i for i in issues if i["rule"] == "fence.unclosed"]
        assert len(hit) == 1 and hit[0]["level"] == "warning"
