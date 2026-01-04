from datetime import date

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth, models, schemas
from .database import Base, engine
from .deps import get_current_user, get_db

Base.metadata.create_all(bind=engine)

app = FastAPI(title="One Day Question API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.post("/auth/signup", response_model=schemas.UserPublic)
def signup(payload: schemas.UserCreate, db: Session = Depends(get_db)):
    hashed_pw = auth.get_password_hash(payload.password)
    user = models.User(email=payload.email, username=payload.username, hashed_password=hashed_pw)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email or username already in use")
    db.refresh(user)
    return user


@app.post("/auth/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    identifier = form_data.username
    user = db.scalar(
        select(models.User).where(
            (models.User.email == identifier) | (models.User.username == identifier)
        )
    )
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = auth.create_access_token(user_id=user.id)
    return schemas.Token(access_token=token)


@app.get("/users/me", response_model=schemas.UserPublic)
def get_me(current_user: models.User = Depends(get_current_user)):
    return current_user


@app.put("/users/me", response_model=schemas.UserPublic)
def update_me(
    payload: schemas.UserUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if payload.username:
        current_user.username = payload.username
    if payload.password:
        current_user.hashed_password = auth.get_password_hash(payload.password)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username already in use")
    db.refresh(current_user)
    return current_user


@app.post("/questions", response_model=schemas.QuestionPublic)
def create_question(
    payload: schemas.QuestionCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not current_user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    question = models.Question(question_date=payload.question_date, prompt=payload.prompt)
    db.add(question)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Question already exists for this date")
    db.refresh(question)
    return question


@app.get("/questions/today", response_model=schemas.QuestionPublic)
def get_today_question(db: Session = Depends(get_db)):
    today = date.today()
    question = db.scalar(select(models.Question).where(models.Question.question_date == today))
    if not question:
        raise HTTPException(status_code=404, detail="No question for today")
    return question


@app.post("/questions/today/answer", response_model=schemas.AnswerMine)
def answer_today(
    payload: schemas.AnswerCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    today = date.today()
    question = db.scalar(select(models.Question).where(models.Question.question_date == today))
    if not question:
        raise HTTPException(status_code=404, detail="No question for today")

    answer = db.scalar(
        select(models.Answer).where(
            (models.Answer.user_id == current_user.id)
            & (models.Answer.question_id == question.id)
        )
    )
    if answer:
        answer.content = payload.content
        answer.is_public = payload.is_public
    else:
        answer = models.Answer(
            user_id=current_user.id,
            question_id=question.id,
            content=payload.content,
            is_public=payload.is_public,
        )
        db.add(answer)

    db.commit()
    db.refresh(answer)
    return answer


@app.get("/questions/today/my-answer", response_model=schemas.AnswerMine)
def get_my_answer(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    today = date.today()
    question = db.scalar(select(models.Question).where(models.Question.question_date == today))
    if not question:
        raise HTTPException(status_code=404, detail="No question for today")

    answer = db.scalar(
        select(models.Answer).where(
            (models.Answer.user_id == current_user.id)
            & (models.Answer.question_id == question.id)
        )
    )
    if not answer:
        raise HTTPException(status_code=404, detail="Answer not found")
    return answer


@app.get("/questions/today/answers", response_model=list[schemas.AnswerPublic])
def get_public_answers(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    today = date.today()
    question = db.scalar(select(models.Question).where(models.Question.question_date == today))
    if not question:
        raise HTTPException(status_code=404, detail="No question for today")

    has_answer = db.scalar(
        select(models.Answer.id).where(
            (models.Answer.user_id == current_user.id)
            & (models.Answer.question_id == question.id)
        )
    )
    if not has_answer:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Answer required before viewing others",
        )

    results = db.execute(
        select(
            models.Answer,
            func.count(models.AnswerLike.id).label("like_count"),
        )
        .outerjoin(models.AnswerLike, models.AnswerLike.answer_id == models.Answer.id)
        .where(models.Answer.question_id == question.id)
        .where(models.Answer.is_public.is_(True))
        .group_by(models.Answer.id)
        .order_by(models.Answer.created_at.asc())
    ).all()

    return [
        schemas.AnswerPublic(
            id=answer.id,
            user_id=answer.user_id,
            question_id=answer.question_id,
            content=answer.content,
            is_public=answer.is_public,
            created_at=answer.created_at,
            updated_at=answer.updated_at,
            like_count=like_count,
        )
        for answer, like_count in results
    ]


@app.post("/answers/{answer_id}/like")
def like_answer(
    answer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    answer = db.get(models.Answer, answer_id)
    if not answer or not answer.is_public:
        raise HTTPException(status_code=404, detail="Answer not found")
    if answer.user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot like your own answer")

    has_answer = db.scalar(
        select(models.Answer.id).where(
            (models.Answer.user_id == current_user.id)
            & (models.Answer.question_id == answer.question_id)
        )
    )
    if not has_answer:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Answer required before liking",
        )

    existing_like = db.scalar(
        select(models.AnswerLike).where(
            (models.AnswerLike.user_id == current_user.id)
            & (models.AnswerLike.answer_id == answer_id)
        )
    )
    if not existing_like:
        db.add(models.AnswerLike(user_id=current_user.id, answer_id=answer_id))
        db.commit()

    like_count = db.scalar(
        select(func.count(models.AnswerLike.id)).where(models.AnswerLike.answer_id == answer_id)
    )
    return {"answer_id": answer_id, "like_count": like_count}
