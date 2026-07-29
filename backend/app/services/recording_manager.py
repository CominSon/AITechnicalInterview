import uuid
from pathlib import Path

import aiofiles
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.entities import RecordingMetadata


class RecordingManager:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.base_dir = Path(self.settings.recordings_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _stream_path(self, interview_id: uuid.UUID, stream_type: str) -> Path:
        d = self.base_dir / str(interview_id) / stream_type
        d.mkdir(parents=True, exist_ok=True)
        return d / "recording.webm"

    def recording_path(self, interview_id: uuid.UUID, stream_type: str) -> Path:
        return self._stream_path(interview_id, stream_type)

    def montage_path(self, interview_id: uuid.UUID) -> Path:
        return self.base_dir / str(interview_id) / "montage.mp4"

    async def save_chunk(
        self,
        db: AsyncSession,
        interview_id: uuid.UUID,
        stream_type: str,
        chunk_index: int,
        data: bytes,
    ) -> RecordingMetadata:
        path = self._stream_path(interview_id, stream_type)
        mode = "ab" if chunk_index > 0 else "wb"
        async with aiofiles.open(path, mode) as f:
            await f.write(data)

        result = await db.execute(
            select(RecordingMetadata).where(
                RecordingMetadata.interview_id == interview_id,
                RecordingMetadata.stream_type == stream_type,
            )
        )
        meta = result.scalar_one_or_none()
        if meta is None:
            meta = RecordingMetadata(
                interview_id=interview_id,
                stream_type=stream_type,
                file_path=str(path),
                chunk_count=1,
            )
            db.add(meta)
        else:
            meta.chunk_count = chunk_index + 1
        return meta
