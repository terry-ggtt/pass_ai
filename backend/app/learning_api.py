"""Private learning and adaptive practice API; every route scopes ownership before reading learning data."""
from pydantic import BaseModel,Field
from fastapi import APIRouter
from .sharing_api import DB,USER
from .auth import course_owned
from .learning import profile,adaptive,start_adaptive
from .study import exam_view

router=APIRouter(prefix='/api/v1',tags=['learning'])


class AdaptiveInput(BaseModel):
    """Bounded selection; shared cohorts require explicit private-course association and current membership."""
    shared_course_ids:list[str]=Field(default_factory=list,max_length=1)
    count:int=Field(default=5,ge=1,le=30)
    minutes:int=Field(default=20,ge=1,le=180)


@router.get('/courses/{course_id}/learning-profile')
def learning_profile(course_id:str,db:DB,user:USER):
    """Return profile for owned course_id to user; another user's course is 404."""
    return profile(db,course_owned(db,course_id,user))


@router.post('/courses/{course_id}/adaptive/preview')
def preview(course_id:str,command:AdaptiveInput,db:DB,user:USER):
    """Return ranked question summaries and scoring factors without leaking answers before practice."""
    result=adaptive(db,course_owned(db,course_id,user),user,command.shared_course_ids,command.count)
    result['items']=[{k:v for k,v in item.items() if k!='content'}|{'content':{k:item['content'].get(k) for k in ('stem','type','difficulty','knowledge')}} for item in result['items']]
    return result


@router.post('/courses/{course_id}/adaptive/start',status_code=201)
def start(course_id:str,command:AdaptiveInput,db:DB,user:USER):
    """Create timed owner-only practice from current authorized selection; return safe exam view without reference answers."""
    course=course_owned(db,course_id,user,lock=True)
    exam=start_adaptive(db,course,user,command)
    db.commit()
    return exam_view(exam)
