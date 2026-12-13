# Markdown 代码示例同步

此示例演示如何在 Markdown 中标记代码围栏，让它与一个完整的 Python 源文件保持一致。`src/quote_total.py` 使用标准库 `decimal` 计算含税金额，并可直接运行：

```sh
python3 examples/code-snippets/src/quote_total.py
```

预期输出：

```text
含税合计：39.75 元
```

下面的标记必须紧邻代码围栏之前。`path` 相对于本 Markdown 文件所在目录；同步时会用源文件全文替换围栏中的内容：

<!-- doc-forge:snippet path="src/quote_total.py" -->
```python
from decimal import Decimal, ROUND_HALF_UP


def calculate_total(unit_price: Decimal, quantity: int, tax_rate: Decimal) -> Decimal:
    if unit_price < 0:
        raise ValueError("unit_price must not be negative")
    if quantity < 1:
        raise ValueError("quantity must be positive")
    if not Decimal("0") <= tax_rate <= Decimal("1"):
        raise ValueError("tax_rate must be between 0 and 1")

    total = unit_price * quantity * (Decimal("1") + tax_rate)
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def main() -> None:
    total = calculate_total(Decimal("12.50"), quantity=3, tax_rate=Decimal("0.06"))
    print(f"含税合计：{total:.2f} 元")


if __name__ == "__main__":
    main()
```

从仓库根目录安装 Doc Forge 后，先用 `--check` 检查示例是否同步。此模式不会修改文件；如果源文件和代码块有差异，命令会报告差异并以非零状态结束：

```sh
uv run doc-forge sync-snippets examples/code-snippets/README.md --check
```

编辑 `src/quote_total.py` 后，运行 `--write` 将整个文件更新到 Markdown 代码块，再运行 `--check` 验证：

```sh
uv run doc-forge sync-snippets examples/code-snippets/README.md --write
uv run doc-forge sync-snippets examples/code-snippets/README.md --check
```

同步只更新被标记的代码围栏，不会覆盖说明文字或围栏外内容。完整文件同步适合展示配置、脚本或小型模块；若文档只需要源文件的一部分，应将该部分单独维护为文件，再通过标记引用。
