from datetime import date, datetime

from pydantic import BaseModel, EmailStr, Field


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8)


class UserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=50)
    password: str | None = Field(default=None, min_length=8)


class UserPublic(BaseModel):
    id: int
    email: EmailStr
    username: str
    is_admin: bool
    created_at: datetime

    class Config:
        orm_mode = True


class QuestionCreate(BaseModel):
    question_date: date
    prompt: str


class QuestionPublic(BaseModel):
    id: int
    question_date: date
    prompt: str

    class Config:
        orm_mode = True


class AnswerCreate(BaseModel):
    content: str = Field(min_length=1)
    is_public: bool = True


class AnswerPublic(BaseModel):
    id: int
    user_id: int
    question_id: int
    content: str
    is_public: bool
    created_at: datetime
    updated_at: datetime
    like_count: int

    class Config:
        orm_mode = True


class AnswerMine(BaseModel):
    id: int
    question_id: int
    content: str
    is_public: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        orm_mode = True
