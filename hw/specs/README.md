# Protocol Specification PDFs

Đặt file PDF đặc tả giao thức vào thư mục này.

## Cấu trúc đề xuất

```
hw/specs/
├── axi4/
│   └── IHI0022H_amba_axi_protocol_spec.pdf    ← ARM AMBA AXI4
├── ahb/
│   └── IHI0033C_amba_ahb_protocol_spec.pdf    ← ARM AMBA AHB
└── apb/
    └── IHI0024C_amba_apb_protocol_spec.pdf    ← ARM AMBA APB
```

## Cách sử dụng

### Qua CLI (main.py)
```bash
uv run python main.py --spec hw/specs/axi4/IHI0022H_amba_axi_protocol_spec.pdf
```

### Qua Python API
```python
from main import run_pipeline

result = run_pipeline(
    rtl_paths=["hw/rtl/axi4_slave/axi4_slave_top.sv"],
    spec_path="hw/specs/axi4/IHI0022H_amba_axi_protocol_spec.pdf",
    protocol="AXI4",
)
```

### Ingest trực tiếp vào Knowledge Base (ChromaDB)
```python
from vlsi_verif.rag import ingest_spec

# Chunk PDF → vector store (một lần, kết quả được cache)
ingest_spec("hw/specs/axi4/IHI0022H_amba_axi_protocol_spec.pdf", protocol="AXI4")
```

## Pipeline xử lý PDF

1. **Node 3 (Check Baseline)**: Kiểm tra protocol đã được ingest chưa
2. **Node 3A (Spec Full)**: Nếu chưa → đọc toàn bộ PDF → trích xuất signals + rules
3. **Node 3B (Spec Delta)**: Nếu rồi → chỉ đọc phần mới, merge với baseline

Thư viện đọc PDF: PyMuPDF (`fitz`) → fallback `pypdf`
