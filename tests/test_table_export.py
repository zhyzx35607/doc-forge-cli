from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path


def run_table_export(source: Path, output: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "doc_forge.cli",
            "table-export",
            str(source),
            "-o",
            str(output),
            *options,
        ],
        text=True,
        capture_output=True,
        check=False,
    )


def read_csv(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as csv_file:
        return list(csv.reader(csv_file))


def test_table_export_preserves_cells_and_disambiguates_repeated_titles(tmp_path: Path) -> None:
    source = tmp_path / "指南.md"
    source.write_text(
        "# 设备指南\n\n"
        "## 设备\n\n"
        "| 名称 | 说明 | 备注 |\n| --- | --- | --- |\n"
        '| 青禾 | 含中文，逗号，并有 "引号" |  |\n'
        "| 命令 | `--force|yes`<br>下一行 | 可用 |\n\n"
        "## 设备\n\n"
        "| 名称 | 说明 |\n| --- | --- |\n| 备用设备 | 第二张表 |\n\n"
        "## 维护\n\n"
        "| 项目 | 状态 |\n| --- | --- |\n| 检查 | 完成 |\n",
        encoding="utf-8",
    )
    output = tmp_path / "全部表格"

    result = run_table_export(source, output)

    assert result.returncode == 0, result.stderr
    assert sorted(path.name for path in output.glob("*.csv")) == [
        "指南-维护.csv",
        "指南-设备-2.csv",
        "指南-设备.csv",
    ]
    assert read_csv(output / "指南-设备.csv") == [
        ["名称", "说明", "备注"],
        ["青禾", '含中文，逗号，并有 "引号"', ""],
        ["命令", "--force|yes\n下一行", "可用"],
    ]
    assert read_csv(output / "指南-设备-2.csv") == [
        ["名称", "说明"],
        ["备用设备", "第二张表"],
    ]

    selected_output = tmp_path / "指定表格"
    selected = run_table_export(source, selected_output, "--table", "维护")

    assert selected.returncode == 0, selected.stderr
    assert [path.name for path in selected_output.glob("*.csv")] == ["指南-维护.csv"]
    assert read_csv(selected_output / "指南-维护.csv") == [
        ["项目", "状态"],
        ["检查", "完成"],
    ]

    second_output = tmp_path / "序号选择"
    second = run_table_export(source, second_output, "--table", "2")

    assert second.returncode == 0, second.stderr
    assert [path.name for path in second_output.glob("*.csv")] == ["指南-设备.csv"]
    assert read_csv(second_output / "指南-设备.csv")[1] == ["备用设备", "第二张表"]


def test_table_export_recurses_over_directories_and_skips_documents_without_tables(
    tmp_path: Path,
) -> None:
    source = tmp_path / "文档"
    (source / "章节").mkdir(parents=True)
    (source / "目录.md").write_text(
        "库存如下。\n\n| 名称 | 数量 |\n| --- | --- |\n| 茶叶 | 3 |\n",
        encoding="utf-8",
    )
    (source / "章节" / "清单.md").write_text(
        "## 物资\n\n| 名称 | 数量 |\n| --- | --- |\n| 纸张 | 12 |\n",
        encoding="utf-8",
    )
    (source / "空白.md").write_text("# 没有表格\n\n只有说明文字。\n", encoding="utf-8")
    output = tmp_path / "导出"

    result = run_table_export(source, output)

    assert result.returncode == 0, result.stderr
    assert sorted(path.name for path in output.glob("*.csv")) == [
        "目录-表格-1.csv",
        "章节-清单-物资.csv",
    ]
    assert read_csv(output / "目录-表格-1.csv") == [["名称", "数量"], ["茶叶", "3"]]
    assert read_csv(output / "章节-清单-物资.csv") == [["名称", "数量"], ["纸张", "12"]]


def test_table_export_reports_a_document_without_tables(tmp_path: Path) -> None:
    source = tmp_path / "说明.md"
    source.write_text("# 只有说明\n\n这里没有任何 Markdown 表格。\n", encoding="utf-8")
    output = tmp_path / "导出"

    result = run_table_export(source, output)

    assert result.returncode == 0, result.stderr
    assert "没有在 Markdown 文档中找到表格" in result.stdout
    assert not output.exists()


def test_table_export_ignores_escaped_unpaired_backticks(tmp_path: Path) -> None:
    source = tmp_path / "转义符号.md"
    source.write_text(
        r"前文的转义反引号 \` 不应开启代码跨度。"
        "\n\n| 文本 | 另一列 |\n| --- | --- |\n"
        r"| \`x | 右侧单元格 |"
        "\n",
        encoding="utf-8",
    )
    output = tmp_path / "导出"

    result = run_table_export(source, output)

    assert result.returncode == 0, result.stderr
    assert read_csv(output / "转义符号-表格-1.csv") == [
        ["文本", "另一列"],
        ["`x", "右侧单元格"],
    ]


def test_table_export_ignores_unclosed_backticks_before_a_table(tmp_path: Path) -> None:
    source = tmp_path / "未闭合反引号.md"
    source.write_text(
        "Unmatched ` marker.\n\n"
        "| A | B |\n| --- | --- |\n| x | y |\n",
        encoding="utf-8",
    )
    output = tmp_path / "导出"

    result = run_table_export(source, output)

    assert result.returncode == 0, result.stderr
    assert read_csv(output / "未闭合反引号-表格-1.csv") == [["A", "B"], ["x", "y"]]
