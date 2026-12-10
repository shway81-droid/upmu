"""학년도·월 계산과 진행 기록(이어하기용)."""
import calendar
import json
import os
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class YearMonth:
    year: int
    month: int

    @property
    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


def default_school_year(today: date) -> int:
    """학년도는 3월 1일부터 다음 해 2월 말일까지."""
    return today.year if today.month >= 3 else today.year - 1


def year_choices(found: list[int], today: date) -> tuple[list[int], int, bool]:
    """분장표에서 찾은 학년도 → (고를 수 있는 값, 처음 값, 잠글지).
    1개면 그 값으로 잠그고, 여럿이면 그것들만 고르게 하고, 없으면 오늘 날짜 기준 앞뒤 1년."""
    y = default_school_year(today)
    if len(found) == 1:
        return [found[0]], found[0], True
    if found:
        return list(found), (y if y in found else max(found)), False
    return [y - 1, y, y + 1], y, False


def school_months(school_year: int, today: date) -> list[YearMonth]:
    """3월~다음 해 2월 가운데 today가 속한 달까지."""
    months = [YearMonth(school_year, m) for m in range(3, 13)]
    months += [YearMonth(school_year + 1, m) for m in (1, 2)]
    limit = (today.year, today.month)
    return [ym for ym in months if (ym.year, ym.month) <= limit]


def month_bounds(ym: YearMonth) -> tuple[date, date]:
    last = calendar.monthrange(ym.year, ym.month)[1]
    return date(ym.year, ym.month, 1), date(ym.year, ym.month, last)


def month_folder(ym: YearMonth, school_year: int) -> str:
    return f"{ym.month}월" if ym.year == school_year else f"{ym.year}년 {ym.month}월"


@dataclass
class BatchRecord:
    person: str
    ym: str
    page: int
    listed: int
    checked: int
    non_electronic: int
    body_saved: int
    files_saved: int
    status: str          # done · empty · skipped
    note: str = ""
    at: str = ""
    open: bool = False   # 그 달이 아직 끝나지 않았을 때 받은 묶음. 다음 실행에서 다시 받는다


class Progress:
    """어디까지 받았는지. 기록할 때마다 바로 파일에 쓴다."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._batches: list[BatchRecord] = []
        self._months: set[str] = set()
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._batches = [BatchRecord(**b) for b in data.get("batches", [])]
            self._months = set(data.get("months_done", []))

    @staticmethod
    def _mkey(person: str, ym: str) -> str:
        return f"{person}|{ym}"

    def batch_done(self, person: str, ym: str, page: int) -> bool:
        return any(b.person == person and b.ym == ym and b.page == page and not b.open for b in self._batches)

    def has_open(self, person: str, ym: str) -> bool:
        return any(b.person == person and b.ym == ym and b.open for b in self._batches)

    def drop_month(self, person: str, ym: str) -> None:
        """아직 끝나지 않은 달을 다시 받기 전에 그 달의 지난 기록을 지운다(빈 달 기록이 남지 않게)."""
        self._batches = [b for b in self._batches if not (b.person == person and b.ym == ym)]
        self._save()

    def month_done(self, person: str, ym: str) -> bool:
        return self._mkey(person, ym) in self._months

    def record(self, rec: BatchRecord) -> None:
        self._batches = [
            b for b in self._batches if not (b.person == rec.person and b.ym == rec.ym and b.page == rec.page)
        ]
        self._batches.append(rec)
        self._save()

    def finish_month(self, person: str, ym: str) -> None:
        self._months.add(self._mkey(person, ym))
        self._save()

    def records(self) -> list[BatchRecord]:
        return list(self._batches)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        data = {"batches": [asdict(b) for b in self._batches], "months_done": sorted(self._months)}
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)
