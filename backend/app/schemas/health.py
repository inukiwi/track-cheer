from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    version: str
    message: str


class ReadinessResponse(BaseModel):
    status: str
    version: str
    database: str
    storage: str
