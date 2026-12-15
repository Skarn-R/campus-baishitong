"""当前发布目录的请求级快照。"""
from agent.sop.models import Matter


class SOPEngine:
    def __init__(self, matters: list[Matter]):
        self._matters = {item.id: item for item in matters}

    def list_matters(self) -> list[dict]:
        return [self.get(key) for key in self._matters]

    def get(self, matter_id: str) -> dict:
        return self._matters[matter_id].model_dump()

    def find(self, query: str) -> dict | None:
        hits = self.matches(query)
        return hits[0] if len(hits) == 1 else None

    def matches(self, query: str) -> list[dict]:
        """优先保留较长的名称，避免子串触发第二个事项。"""
        text = query.casefold()
        candidates = []
        for item in self._matters.values():
            for name in [item.name, *item.aliases]:
                start = text.find(name.casefold())
                if start >= 0:
                    candidates.append((start, -len(name), item.id))
        result = {}
        end = 0
        for start, negative_length, key in sorted(candidates):
            if start >= end:
                result[key] = self.get(key)
                end = start - negative_length
        return list(result.values())
