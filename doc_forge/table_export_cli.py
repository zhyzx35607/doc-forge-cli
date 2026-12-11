"""独立的 ``table-export`` 命令行入口。"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from doc_forge.table_export import export_tables


class _ChineseParser(argparse.ArgumentParser):
    """为独立命令提供简体中文帮助和错误信息。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._positionals.title = "位置参数"
        self._optionals.title = "选项"
        for action in self._actions:
            if action.dest == "help":
                action.help = "显示此帮助信息并退出"

    def format_help(self) -> str:
        return super().format_help().replace("usage: ", "用法：", 1)

    def format_usage(self) -> str:
        return super().format_usage().replace("usage: ", "用法：", 1)

    def error(self, message: str) -> None:
        for original, translated in (
            ("the following arguments are required: ", "缺少必填参数："),
            ("unrecognized arguments: ", "无法识别的参数："),
            ("expected one argument", "需要一个参数值"),
        ):
            message = message.replace(original, translated)
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: 错误：{message}\n")


def make_parser() -> argparse.ArgumentParser:
    parser = _ChineseParser(
        prog="table-export",
        description="从单个 Markdown 文件或目录中的文档提取表格并导出为独立 CSV 文件。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例：\n"
            "  table-export 文档.md -o CSV文件夹\n"
            "  table-export 文档目录 -o CSV文件夹\n"
            "  table-export 文档.md -o CSV文件夹 --table 2\n"
            "  table-export 文档.md -o CSV文件夹 --table 设备清单"
        ),
    )
    parser.add_argument(
        "source",
        type=Path,
        metavar="输入文件或目录",
        help="Markdown 文件，或递归处理的文档目录",
    )
    parser.add_argument(
        "-o",
        "--output",
        "--out",
        dest="out",
        required=True,
        type=Path,
        metavar="输出目录",
        help="CSV 文件输出目录，不存在时自动创建",
    )
    parser.add_argument(
        "--table",
        action="append",
        default=[],
        metavar="标题或序号",
        help="只导出指定标题或序号（从 1 开始），可重复指定",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    try:
        exported = export_tables(args.source, args.out, args.table)
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    if exported:
        print(f"已导出 {len(exported)} 个 CSV 文件到：{args.out.resolve()}")
    else:
        print(f"没有在 Markdown 文档中找到表格：{args.source.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

