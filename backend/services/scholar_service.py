import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from backend.core.config import get_settings


class ScholarSearchError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    if not inverted_index:
        return None
    words_by_pos: dict[int, str] = {}
    for word, positions in inverted_index.items():
        for pos in positions:
            words_by_pos[pos] = word
    if not words_by_pos:
        return None
    max_pos = max(words_by_pos.keys())
    tokens = [words_by_pos.get(i, "") for i in range(max_pos + 1)]
    text = " ".join(t for t in tokens if t).strip()
    return text or None


def _clean_html(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None


class ScholarService:
    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    async def search_openalex(
        self,
        query: str,
        *,
        limit: int = 10,
        year: int | None = None,
        author: str | None = None,
        doi: str | None = None,
        venue: str | None = None,
    ) -> list[dict[str, Any]]:
        settings = get_settings()
        params: dict[str, Any] = {
            "per-page": min(max(limit, 1), 25),
            "sort": "relevance_score:desc",
        }
        if settings.openalex_mailto:
            params["mailto"] = settings.openalex_mailto

        filters: list[str] = []
        if doi:
            clean_doi = doi.replace("https://doi.org/", "").strip()
            filters.append(f"doi:https://doi.org/{clean_doi}")
        if year:
            filters.append(f"publication_year:{year}")
        if filters:
            params["filter"] = ",".join(filters)

        search_terms = " ".join(p for p in [query, author, venue] if p).strip()
        if search_terms:
            params["search"] = search_terms

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get("https://api.openalex.org/works", params=params)
        except httpx.RequestError as exc:
            raise ScholarSearchError("Unable to reach OpenAlex scholarly database.") from exc

        if response.status_code >= 400:
            raise ScholarSearchError(f"OpenAlex search returned HTTP {response.status_code}.")

        data = response.json()
        results: list[dict[str, Any]] = []
        for work in data.get("results", []):
            authorships = work.get("authorships") or []
            authors = [
                a.get("author", {}).get("display_name")
                for a in authorships
                if a.get("author", {}).get("display_name")
            ]
            primary_location = work.get("primary_location") or {}
            source_obj = primary_location.get("source") or {}
            oa = work.get("open_access") or {}
            best_oa = work.get("best_oa_location") or {}
            doi_url = work.get("doi")
            clean_doi = doi_url.replace("https://doi.org/", "") if isinstance(doi_url, str) else None
            official_url = (
                primary_location.get("landing_page_url")
                or doi_url
                or work.get("id")
            )
            pdf_url = best_oa.get("pdf_url") or oa.get("oa_url") or primary_location.get("pdf_url")
            concepts = [
                c.get("display_name")
                for c in (work.get("concepts") or [])[:5]
                if c.get("display_name")
            ]

            results.append(
                {
                    "external_id": work.get("id") or f"openalex:{clean_doi or work.get('title')}",
                    "source": "openalex",
                    "title": work.get("title") or "Untitled Work",
                    "authors": authors,
                    "abstract": reconstruct_openalex_abstract(work.get("abstract_inverted_index")),
                    "publication_year": work.get("publication_year"),
                    "venue": source_obj.get("display_name"),
                    "doi": clean_doi,
                    "citation_count": work.get("cited_by_count"),
                    "is_open_access": bool(oa.get("is_oa")),
                    "official_url": official_url,
                    "pdf_url": pdf_url,
                    "topics": concepts,
                }
            )
        return results

    async def search_crossref(
        self,
        query: str,
        *,
        limit: int = 8,
        year: int | None = None,
        author: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "query": query,
            "rows": min(max(limit, 1), 20),
        }
        if author:
            params["query.author"] = author
        if year:
            params["filter"] = f"from-pub-date:{year}-01-01,until-pub-date:{year}-12-31"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get("https://api.crossref.org/works", params=params)
        except httpx.RequestError as exc:
            raise ScholarSearchError("Unable to reach Crossref API.") from exc

        if response.status_code >= 400:
            raise ScholarSearchError(f"Crossref search returned HTTP {response.status_code}.")

        items = (response.json().get("message") or {}).get("items", [])
        results: list[dict[str, Any]] = []
        for item in items:
            titles = item.get("title") or []
            title = titles[0] if titles else "Untitled Work"
            authors = []
            for a in item.get("author") or []:
                full = " ".join(p for p in [a.get("given"), a.get("family")] if p).strip()
                if full:
                    authors.append(full)
            pub_parts = (
                (item.get("published-print") or item.get("published-online") or item.get("created") or {})
                .get("date-parts", [[]])
            )
            pub_year = pub_parts[0][0] if pub_parts and pub_parts[0] else None
            doi = item.get("DOI")
            container = item.get("container-title") or []
            pdf_url = None
            for link in item.get("link") or []:
                if link.get("content-type") == "application/pdf":
                    pdf_url = link.get("URL")
                    break
            results.append(
                {
                    "external_id": f"crossref:{doi}" if doi else f"crossref:{title[:80]}",
                    "source": "crossref",
                    "title": title,
                    "authors": authors,
                    "abstract": _clean_html(item.get("abstract")),
                    "publication_year": pub_year,
                    "venue": container[0] if container else None,
                    "doi": doi,
                    "citation_count": item.get("is-referenced-by-count"),
                    "is_open_access": bool(pdf_url),
                    "official_url": item.get("URL") or (f"https://doi.org/{doi}" if doi else None),
                    "pdf_url": pdf_url,
                    "topics": (item.get("subject") or [])[:5],
                }
            )
        return results

    async def search_arxiv(self, query: str, *, limit: int = 8) -> list[dict[str, Any]]:
        params = {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": min(max(limit, 1), 20),
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get("https://export.arxiv.org/api/query", params=params)
        except httpx.RequestError as exc:
            raise ScholarSearchError("Unable to reach arXiv API.") from exc

        if response.status_code >= 400:
            raise ScholarSearchError(f"arXiv search returned HTTP {response.status_code}.")

        ns = {"atom": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(response.text)
        results: list[dict[str, Any]] = []
        for entry in root.findall("atom:entry", ns):
            entry_id = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
            title = re.sub(r"\s+", " ", entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
            summary = re.sub(r"\s+", " ", entry.findtext("atom:summary", default="", namespaces=ns) or "").strip()
            published = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
            pub_year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
            authors = [
                (a.findtext("atom:name", default="", namespaces=ns) or "").strip()
                for a in entry.findall("atom:author", ns)
            ]
            authors = [a for a in authors if a]
            pdf_url = None
            for link in entry.findall("atom:link", ns):
                if link.attrib.get("title") == "pdf":
                    pdf_url = link.attrib.get("href")
                    break
            if not pdf_url and entry_id:
                pdf_url = entry_id.replace("/abs/", "/pdf/") + ".pdf"
            categories = [
                c.attrib.get("term")
                for c in entry.findall("atom:category", ns)
                if c.attrib.get("term")
            ][:5]

            results.append(
                {
                    "external_id": entry_id or f"arxiv:{title[:80]}",
                    "source": "arxiv",
                    "title": title or "Untitled Preprint",
                    "authors": authors,
                    "abstract": summary or None,
                    "publication_year": pub_year,
                    "venue": "arXiv",
                    "doi": None,
                    "citation_count": None,
                    "is_open_access": True,
                    "official_url": entry_id or None,
                    "pdf_url": pdf_url,
                    "topics": categories,
                }
            )
        return results

    async def search_pubmed(self, query: str, *, limit: int = 8) -> list[dict[str, Any]]:
        settings = get_settings()
        esearch_params: dict[str, Any] = {
            "db": "pubmed",
            "term": query,
            "retmax": min(max(limit, 1), 15),
            "retmode": "json",
        }
        if settings.ncbi_api_key:
            esearch_params["api_key"] = settings.ncbi_api_key

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                search_resp = await client.get(
                    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                    params=esearch_params,
                )
                if search_resp.status_code >= 400:
                    raise ScholarSearchError(f"PubMed search returned HTTP {search_resp.status_code}.")
                id_list = (search_resp.json().get("esearchresult") or {}).get("idlist") or []
                if not id_list:
                    return []

                summary_params: dict[str, Any] = {
                    "db": "pubmed",
                    "id": ",".join(id_list),
                    "retmode": "json",
                }
                if settings.ncbi_api_key:
                    summary_params["api_key"] = settings.ncbi_api_key
                sum_resp = await client.get(
                    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
                    params=summary_params,
                )
                if sum_resp.status_code >= 400:
                    raise ScholarSearchError(f"PubMed summary returned HTTP {sum_resp.status_code}.")
        except httpx.RequestError as exc:
            raise ScholarSearchError("Unable to reach PubMed API.") from exc

        result_map = sum_resp.json().get("result") or {}
        results: list[dict[str, Any]] = []
        for pmid in id_list:
            item = result_map.get(pmid)
            if not isinstance(item, dict):
                continue
            pubdate = item.get("pubdate") or ""
            year_match = re.search(r"\b(19|20)\d{2}\b", pubdate)
            pub_year = int(year_match.group(0)) if year_match else None
            authors = [a.get("name") for a in item.get("authors") or [] if a.get("name")]
            doi = None
            for aid in item.get("articleids") or []:
                if aid.get("idtype") == "doi":
                    doi = aid.get("value")
                    break
            results.append(
                {
                    "external_id": f"pubmed:{pmid}",
                    "source": "pubmed",
                    "title": item.get("title") or "Untitled PubMed Record",
                    "authors": authors,
                    "abstract": None,
                    "publication_year": pub_year,
                    "venue": item.get("fulljournalname") or item.get("source"),
                    "doi": doi,
                    "citation_count": None,
                    "is_open_access": False,
                    "official_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    "pdf_url": None,
                    "topics": [],
                }
            )
        return results

    async def search_semantic_scholar(self, query: str, *, limit: int = 8) -> list[dict[str, Any]]:
        settings = get_settings()
        headers = {}
        if settings.semantic_scholar_api_key:
            headers["x-api-key"] = settings.semantic_scholar_api_key
        params = {
            "query": query,
            "limit": min(max(limit, 1), 15),
            "fields": "title,authors,abstract,year,venue,citationCount,isOpenAccess,openAccessPdf,externalIds,url,fieldsOfStudy",
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    "https://api.semanticscholar.org/graph/v1/paper/search",
                    params=params,
                    headers=headers,
                )
        except httpx.RequestError as exc:
            raise ScholarSearchError("Unable to reach Semantic Scholar API.") from exc

        if response.status_code >= 400:
            raise ScholarSearchError(f"Semantic Scholar search returned HTTP {response.status_code}.")

        results: list[dict[str, Any]] = []
        for item in response.json().get("data") or []:
            ext_ids = item.get("externalIds") or {}
            oa_pdf = item.get("openAccessPdf") or {}
            results.append(
                {
                    "external_id": f"s2:{item.get('paperId')}",
                    "source": "semantic_scholar",
                    "title": item.get("title") or "Untitled Paper",
                    "authors": [a.get("name") for a in item.get("authors") or [] if a.get("name")],
                    "abstract": item.get("abstract"),
                    "publication_year": item.get("year"),
                    "venue": item.get("venue"),
                    "doi": ext_ids.get("DOI"),
                    "citation_count": item.get("citationCount"),
                    "is_open_access": bool(item.get("isOpenAccess")),
                    "official_url": item.get("url"),
                    "pdf_url": oa_pdf.get("url"),
                    "topics": (item.get("fieldsOfStudy") or [])[:5],
                }
            )
        return results

    async def search(
        self,
        query: str,
        *,
        source: str = "openalex",
        limit: int = 10,
        year: int | None = None,
        author: str | None = None,
        doi: str | None = None,
        venue: str | None = None,
        domain: str | None = None,
    ) -> dict[str, Any]:
        full_query = " ".join(p for p in [query, domain] if p).strip()
        providers_used: list[str] = []
        errors: list[str] = []
        papers: list[dict[str, Any]] = []

        selected = (source or "openalex").lower()
        if selected in ("all", "openalex"):
            try:
                oa_results = await self.search_openalex(
                    full_query, limit=limit, year=year, author=author, doi=doi, venue=venue
                )
                papers.extend(oa_results)
                providers_used.append("openalex")
            except ScholarSearchError as exc:
                errors.append(exc.message)

        if selected in ("all", "crossref"):
            try:
                cr_results = await self.search_crossref(
                    full_query, limit=min(limit, 8), year=year, author=author
                )
                papers.extend(cr_results)
                providers_used.append("crossref")
            except ScholarSearchError as exc:
                errors.append(exc.message)

        if selected in ("all", "arxiv"):
            try:
                ax_results = await self.search_arxiv(full_query, limit=min(limit, 8))
                papers.extend(ax_results)
                providers_used.append("arxiv")
            except ScholarSearchError as exc:
                errors.append(exc.message)

        if selected == "pubmed":
            try:
                pm_results = await self.search_pubmed(full_query, limit=limit)
                papers.extend(pm_results)
                providers_used.append("pubmed")
            except ScholarSearchError as exc:
                errors.append(exc.message)

        if selected == "semantic_scholar":
            try:
                s2_results = await self.search_semantic_scholar(full_query, limit=limit)
                papers.extend(s2_results)
                providers_used.append("semantic_scholar")
            except ScholarSearchError as exc:
                errors.append(exc.message)

        # Deduplicate by DOI or normalized title
        seen_keys: set[str] = set()
        unique_papers: list[dict[str, Any]] = []
        for paper in papers:
            key = (paper.get("doi") or "").lower().strip() or re.sub(
                r"\W+", "", (paper.get("title") or "").lower()
            )
            if key and key in seen_keys:
                continue
            if key:
                seen_keys.add(key)
            unique_papers.append(paper)

        return {
            "papers": unique_papers,
            "providers_used": providers_used,
            "errors": errors,
        }


scholar_service = ScholarService()
