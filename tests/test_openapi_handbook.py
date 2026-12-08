from pathlib import Path

from doc_forge.openapi_handbook import generate_handbook


def test_same_file_references_render_request_response_and_curl(tmp_path: Path) -> None:
    spec = tmp_path / "books.yaml"
    spec.write_text(
        """openapi: 3.1.0
info: {title: 纸舟图书服务, version: 1.0.0}
servers: [{url: https://books.example.test/v1}]
paths:
  /books/{bookId}/loans:
    post:
      operationId: createLoan
      tags: [Loans]
      summary: 创建借阅记录
      parameters:
        - {$ref: '#/components/parameters/BookId'}
      requestBody:
        $ref: '#/components/requestBodies/CreateLoan'
      responses:
        '201':
          $ref: '#/components/responses/LoanCreated'
components:
  parameters:
    BookId:
      name: bookId
      in: path
      required: true
      schema: {type: string}
      example: bk-1042
  requestBodies:
    CreateLoan:
      required: true
      content:
        application/json:
          schema: {$ref: '#/components/schemas/LoanRequest'}
          example: {memberId: mb-238}
  responses:
    LoanCreated:
      description: 借阅记录已创建。
      content:
        application/json:
          schema: {$ref: '#/components/schemas/Loan'}
          example: {id: ln-8031, dueDate: '2026-12-22'}
  schemas:
    LoanRequest:
      type: object
      description: 创建借阅所需字段。
      required: [memberId]
      properties:
        memberId: {type: string}
    Loan:
      type: object
      description: 已登记的借阅记录。
      properties:
        id: {type: string}
        dueDate: {type: string, format: date}
""",
        encoding="utf-8",
    )

    pages = generate_handbook(spec, same_file_only=True)
    endpoint = pages["tags/loans/create-loan.md"]

    assert "创建借阅记录" in endpoint
    assert "| `bookId` | 路径 | string | 是 |" in endpoint
    assert "## 请求体" in endpoint
    assert '"memberId": "mb-238"' in endpoint
    assert "### `201` — 借阅记录已创建。" in endpoint
    assert '"dueDate": "2026-12-22"' in endpoint
    assert "[Loan](../../schemas/loan.md)" in endpoint
    assert "curl --globoff -X POST" in endpoint
    assert "https://books.example.test/v1/books/bk-1042/loans" in endpoint
    assert '"memberId": "mb-238"' in endpoint.split("## cURL 示例", 1)[1]
    assert "创建借阅所需字段。" in pages["schemas/loan-request.md"]


def test_external_reference_is_reported_without_fetching(tmp_path: Path) -> None:
    spec = tmp_path / "external.yaml"
    spec.write_text(
        """openapi: 3.0.3
info: {title: Example, version: 1.0.0}
paths:
  /items:
    get:
      tags: [Items]
      operationId: listItems
      summary: 列出项目
      responses:
        '200':
          description: 成功
          content:
            application/json:
              schema: {$ref: 'https://schemas.example.test/item.yaml#/Item'}
""",
        encoding="utf-8",
    )

    pages = generate_handbook(spec, same_file_only=True)

    assert "https://schemas.example.test/item.yaml#/Item" in pages["reports/openapi-report.md"]
    assert "列出项目" in pages["tags/items/list-items.md"]
