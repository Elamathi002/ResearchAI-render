from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx
import pymupdf

from backend.tests.conftest import register_and_login


def _make_sample_pdf(text_pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for content in text_pages:
        page = doc.new_page()
        page.insert_text((72, 72), content)
    data = doc.tobytes()
    doc.close()
    return data


def test_openalex_search_and_save_paper(client: TestClient) -> None:
    reg = register_and_login(client, email="searcher@uni.edu")
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    mock_openalex_payload = {
        "results": [
            {
                "id": "https://openalex.org/W123456",
                "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP",
                "publication_year": 2020,
                "cited_by_count": 4200,
                "doi": "https://doi.org/10.5555/rag2020",
                "authorships": [
                    {"author": {"display_name": "Patrick Lewis"}},
                    {"author": {"display_name": "Ethan Perez"}},
                ],
                "primary_location": {
                    "landing_page_url": "https://proceedings.neurips.cc/paper/2020",
                    "source": {"display_name": "NeurIPS"},
                },
                "open_access": {"is_oa": True, "oa_url": "https://arxiv.org/pdf/2005.11401.pdf"},
                "abstract_inverted_index": {
                    "Retrieval": [0],
                    "augmented": [1],
                    "generation": [2],
                    "improves": [3],
                    "accuracy.": [4],
                },
                "concepts": [{"display_name": "Natural language processing"}],
            }
        ]
    }

    mock_response = httpx.Response(200, json=mock_openalex_payload)
    with patch("backend.services.scholar_service.httpx.AsyncClient.get", new=AsyncMock(return_value=mock_response)):
        res = client.get("/api/v1/papers/search?q=retrieval+augmented+generation&source=openalex", headers=headers)

    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 1
    paper = body["papers"][0]
    assert paper["title"] == "Retrieval-Augmented Generation for Knowledge-Intensive NLP"
    assert paper["abstract"] == "Retrieval augmented generation improves accuracy."
    assert paper["doi"] == "10.5555/rag2020"
    assert paper["is_open_access"] is True

    # Save paper to library
    save_res = client.post("/api/v1/papers/save", json=paper, headers=headers)
    assert save_res.status_code == 201
    lib_res = client.get("/api/v1/library?item_type=saved", headers=headers)
    assert lib_res.status_code == 200
    assert lib_res.json()["count"] == 1


def test_openalex_upstream_failure_handled_gracefully(client: TestClient) -> None:
    with patch(
        "backend.services.scholar_service.httpx.AsyncClient.get",
        new=AsyncMock(side_effect=httpx.ConnectError("Connection failed")),
    ):
        res = client.get("/api/v1/papers/search?q=transformers&source=openalex")

    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 0
    assert len(body["warnings"]) == 1


def test_pdf_upload_extraction_duplicate_and_isolation(client: TestClient) -> None:
    user_a = register_and_login(client, email="usera@uni.edu")
    user_b = register_and_login(client, email="userb@uni.edu")
    headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    # Reject non-PDF signature
    bad_upload = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"files": ("fake.pdf", b"not-a-real-pdf-file-contents", "application/pdf")},
    )
    assert bad_upload.status_code == 400

    # Valid PDF upload
    pdf_bytes = _make_sample_pdf(
        [
            "Neural Retrieval Study\nAbstract\nWe evaluate hybrid dense and sparse retrieval on academic corpora.",
            "Methodology\nWe benchmark BM25 and dense bi-encoders across 10,000 queries.\nResults\nRecall@10 improved by 14%.",
        ]
    )
    up_res = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"files": ("study.pdf", pdf_bytes, "application/pdf")},
        data={"folder": "RAG", "tags": "retrieval,benchmark"},
    )
    assert up_res.status_code == 201, up_res.text
    uploaded = up_res.json()["uploaded"]
    assert len(uploaded) == 1
    doc_id = uploaded[0]["id"]
    assert uploaded[0]["page_count"] == 2
    assert uploaded[0]["chunk_count"] >= 2
    assert "abstract" in uploaded[0]["sections_available"]

    # Duplicate upload skipped
    dup_res = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"files": ("study_copy.pdf", pdf_bytes, "application/pdf")},
    )
    assert dup_res.status_code == 201
    assert len(dup_res.json()["uploaded"]) == 0
    assert len(dup_res.json()["skipped_duplicates"]) == 1

    # User B cannot access, download, or delete User A's document
    assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/documents/{doc_id}/download", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=headers_b).status_code == 404

    # User A can download and delete
    dl = client.get(f"/api/v1/documents/{doc_id}/download", headers=headers_a)
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF-")

    del_res = client.delete(f"/api/v1/documents/{doc_id}", headers=headers_a)
    assert del_res.status_code == 200
    assert client.get(f"/api/v1/documents/{doc_id}", headers=headers_a).status_code == 404
