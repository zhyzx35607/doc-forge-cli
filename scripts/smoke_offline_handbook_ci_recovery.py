#!/usr/bin/env python3
"""复用真实中文手册和正式 CLI，保留离线目录与 ZIP 的完整交付验证记录。"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import traceback
import zipfile
from datetime import datetime
from pathlib import Path

from smoke_offline_handbook_search import (
    EXAMPLE,
    QUERY,
    ROOT,
    SRCSET_IMAGE,
    add_srcset_fixture,
    check_delivery,
    check_original_build,
    manifest,
    portable_text,
    require,
    run_cli,
)
from smoke_offline_html import _find_chromium


REQUIRED_FILES = {
    "index.html",
    "入门 指南.html",
    "运维手册.html",
    "print.html",
    "assets/阅读流程.svg",
    SRCSET_IMAGE,
    "_offline_site/offline-site.css",
    "_offline_site/offline-site.js",
    "_offline_site/search-index.js",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="保留全部产物的新目录；默认在 $TMPDIR 中创建唯一目录")
    arguments = parser.parse_args()
    if arguments.output_dir:
        evidence = arguments.output_dir.expanduser().resolve()
        if evidence.exists():
            parser.error("--output-dir 必须尚不存在，以免覆盖已有验证记录")
        evidence.mkdir(parents=True)
    else:
        evidence = Path(tempfile.mkdtemp(prefix="doc-forge-offline-handbook-ci-recovery-")).resolve()
    for name in ("logs", "screenshots", "输入留档", "构建留档"):
        (evidence / name).mkdir()
    print(f"验证目录：{evidence}", flush=True)
    source, built = evidence / "输入 中文手册", evidence / "原始 阅读站"
    delivery, archive, extracted = evidence / "交付 手册", evidence / "离线手册.zip", evidence / "解压 手册"
    report = {
        "started_at": datetime.now().astimezone().isoformat(),
        "passed": False,
        "query": QUERY,
        "commands": [],
        "deliveries": [],
        "artifacts": {
            "source": "输入留档/中文手册",
            "build": "构建留档/阅读站",
            "directory": "交付 手册/index.html",
            "zip": "离线手册.zip",
            "extracted": "解压 手册/index.html",
            "report": "verification.json",
            "log": "verification.log",
        },
    }
    log = ["离线手册生成、检查与交付验证", "使用仓库真实示例、正式 CLI 和已有 Chromium；不下载浏览器。"]
    try:
        require(EXAMPLE.is_dir(), f"真实中文示例不存在：{EXAMPLE}")
        original_source = manifest(EXAMPLE)
        shutil.copytree(EXAMPLE, source)
        require(manifest(source) == original_source, "临时输入与仓库真实示例不一致")
        report["example_copy_verified"] = True
        add_srcset_fixture(source)
        augmented_source = manifest(source)
        report["augmented_source_manifest"] = augmented_source
        run_cli(["site", "build", str(source), "--out", str(built), "--title", "中文阅读手册"],
                evidence, report, log)
        site_manifest = manifest(built)
        report["source_manifest"] = original_source
        report["site_manifest"] = site_manifest
        require(REQUIRED_FILES <= site_manifest.keys(), f"阅读站缺少必要文件：{REQUIRED_FILES - site_manifest.keys()}")
        for name in ("offline-site.css", "offline-site.js"):
            require((built / "_offline_site" / name).read_bytes()
                    == (ROOT / "doc_forge/offline_site/assets" / name).read_bytes(),
                    f"站点没有使用仓库真实静态资源：{name}")
        require((built / "assets/阅读流程.svg").read_bytes() == (EXAMPLE / "assets/阅读流程.svg").read_bytes(),
                "站点流程图与真实中文示例不一致")
        require((built / SRCSET_IMAGE).read_bytes() == (source / SRCSET_IMAGE).read_bytes(),
                "站点没有保留 srcset 逗号文件名图片的原始字节")
        report["static_assets_verified"] = True
        run_cli(["site", "bundle", str(built), "--out", str(delivery)], evidence, report, log)
        run_cli(["site", "bundle", str(built), "--out", str(archive)], evidence, report, log)
        with zipfile.ZipFile(archive) as bundle:
            require(set(bundle.namelist()) == site_manifest.keys() and len(bundle.namelist()) == len(site_manifest),
                    "ZIP 文件清单与构建站点不一致，或存在重复文件")
            require(bundle.testzip() is None, "ZIP 文件校验失败")
            bundle.extractall(extracted)
        require(site_manifest == manifest(built) == manifest(delivery) == manifest(extracted),
                "目录交付或 ZIP 解压改变了站点文件内容")
        report["cli_preserved_augmented_source"] = augmented_source == manifest(source)
        require(report["cli_preserved_augmented_source"], "正式 CLI 修改了增强后的临时源文档")
        require(original_source == manifest(EXAMPLE), "仓库中的真实示例发生变化")
        report["manifests_equal"] = True
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            executable = _find_chromium(playwright) or Path(playwright.chromium.executable_path)
            require(executable.is_file(), f"找不到已有 Chromium：{executable}；脚本不会下载浏览器")
            report["browser"] = {"name": executable.name, "headless": True, "offline": True, "downloaded": False}
            browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
            try:
                check_original_build(browser, built, evidence, report)
                source.rename(evidence / report["artifacts"]["source"])
                built.rename(evidence / report["artifacts"]["build"])
                require(not source.exists() and not built.exists(), "原始输入或构建目录没有隔离")
                report["original_paths_removed"] = True
                for label, site in (("目录交付", delivery), ("ZIP解压", extracted)):
                    check_delivery(browser, site, label, evidence, report)
            finally:
                browser.close()
        report["passed"] = True
    except Exception:
        report["traceback"] = traceback.format_exc()
        print(report["traceback"], file=sys.stderr)
    finally:
        report["finished_at"] = datetime.now().astimezone().isoformat()
        (evidence / "verification.json").write_text(
            portable_text(json.dumps(report, ensure_ascii=False, indent=2), evidence) + "\n", encoding="utf-8")
        log.extend([f"验收：{'通过' if report['passed'] else '失败'}", report.get("traceback", ""),
                    "文件清单、浏览器检查和截图位置见 verification.json；CLI 输出见 logs/。"])
        (evidence / "verification.log").write_text(portable_text("\n".join(log), evidence) + "\n", encoding="utf-8")
        print(f"{'PASS' if report['passed'] else 'FAIL'} 报告：{evidence / 'verification.json'}")
        print(f"目录交付：{delivery / 'index.html'}\nZIP 交付：{archive}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
