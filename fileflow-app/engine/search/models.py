from dataclasses import dataclass, field
from typing import List

@dataclass
class KeywordEntry:
    keyword: str
    match_type: str = "exact"         # exact, fuzzy, semantic
    case_sensitive: bool = False

@dataclass
class KeywordManager:
    keywords: List[KeywordEntry] = field(default_factory=list)

    def add_keyword(self, keyword: str, match_type: str = "exact", case_sensitive: bool = False):
        if keyword.strip():
            self.keywords.append(KeywordEntry(keyword.strip(), match_type, case_sensitive))

    def get_keywords(self) -> List[KeywordEntry]:
        return self.keywords
