import re
from typing import List, Dict, Optional


class Chunker:
    def __init__(self, max_chars: int = 800):
        self.max_chars = max_chars
        self.heading_pattern = re.compile(r"^(摘要|引言|绪论|结论|参考文献|\d+\.|\d+\s)")

    def chunk(self, paragraphs: List[str], pages: Optional[List[int]] = None) -> List[Dict[str, object]]:
        chunks: List[Dict[str, object]] = []
        buffer: List[str] = []
        page_start = None
        page_end = None

        for idx, para in enumerate(paragraphs):
            if pages:
                page = pages[idx]
            else:
                page = None

            if self.heading_pattern.match(para) and buffer:
                chunks.append(
                    {
                        "chunk_index": len(chunks) + 1,
                        "text": "\n".join(buffer),
                        "page_start": page_start,
                        "page_end": page_end,
                    }
                )
                buffer = []
                page_start = None
                page_end = None

            if not buffer:
                page_start = page
            buffer.append(para)
            page_end = page

            if sum(len(x) for x in buffer) >= self.max_chars:
                chunks.append(
                    {
                        "chunk_index": len(chunks) + 1,
                        "text": "\n".join(buffer),
                        "page_start": page_start,
                        "page_end": page_end,
                    }
                )
                buffer = []
                page_start = None
                page_end = None

        if buffer:
            chunks.append(
                {
                    "chunk_index": len(chunks) + 1,
                    "text": "\n".join(buffer),
                    "page_start": page_start,
                    "page_end": page_end,
                }
            )
        return chunks
