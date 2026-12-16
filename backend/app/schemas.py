"""Validated public commands and model-output contracts."""
from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, EmailStr, model_validator, computed_field, ConfigDict

Kind = Literal['paper', 'slides', 'teacher_focus', 'reference_answer', 'textbook', 'other']
QuestionType = Literal['choice', 'fill', 'true_false', 'short', 'calculation', 'proof', 'essay']


class Credentials(BaseModel):
    """Account command; normalized by the auth service."""
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class CourseInput(BaseModel):
    """Complete course metadata used by create and replace operations."""
    name: str = Field(min_length=1, max_length=120)
    major: str = Field(default='', max_length=120)
    school: str = Field(default='', max_length=120)
    teacher: str = Field(default='', max_length=120)
    semester: str = Field(default='', max_length=80)
    syllabus_version: str = Field(default='', max_length=80)
    exam_date: date | None = None
    exam_type: str = Field(default='期末闭卷', max_length=80)


class Evidence(BaseModel):
    """A verifiable exact quote on a source page, never a model-invented URL."""
    page: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=2000)


class Rubric(BaseModel):
    """One scoring point with a bounded numeric allocation."""
    point: str = Field(min_length=1, max_length=2000)
    score: float = Field(ge=0, le=1000)
    evidence: str = Field(default='', max_length=2000)


class FigurePoint(BaseModel):
    """A bounded named point in drawing coordinates."""
    label: str = Field(max_length=24)
    x: float = Field(ge=-10000,le=10000,allow_inf_nan=False)
    y: float = Field(ge=-10000,le=10000,allow_inf_nan=False)


class FigureSpec(BaseModel):
    """Declarative drawing only; no executable expressions, HTML or remote URLs."""
    model_config=ConfigDict(extra='forbid')
    kind: Literal['geometry','polynomial','bar']
    points: list[FigurePoint] = Field(default_factory=list,max_length=24)
    edges: list[tuple[int,int]] = Field(default_factory=list,max_length=48)
    coefficients: list[float] = Field(default_factory=list,max_length=7)
    values: list[float] = Field(default_factory=list,max_length=20)
    labels: list[str] = Field(default_factory=list,max_length=20)
    x_range: tuple[float,float] = (-5,5)
    y_range: tuple[float,float] = (-5,5)

    @model_validator(mode='after')
    def check_drawing(self):
        """Validate this spec's finite bounds, indices and type-specific data; return it or raise."""
        import math
        numbers=[*self.coefficients,*self.values,*self.x_range,*self.y_range]
        if any(not math.isfinite(v) or abs(v)>10000 for v in numbers):
            raise ValueError('配图数值超出范围')
        if any(len(label)>24 for label in self.labels):raise ValueError('配图标签过长')
        if any(b<=a or b-a<.001 for a,b in (self.x_range,self.y_range)):
            raise ValueError('配图坐标范围无效')
        if self.kind=='geometry':
            if len(self.points)<2 or not self.edges:raise ValueError('几何图缺少点线')
            if len({p.label for p in self.points})!=len(self.points):raise ValueError('几何点标签重复')
            if any(a==b or min(a,b)<0 or max(a,b)>=len(self.points) for a,b in self.edges):raise ValueError('几何图连线无效')
            if any(not(self.x_range[0]<=p.x<=self.x_range[1] and self.y_range[0]<=p.y<=self.y_range[1]) for p in self.points):raise ValueError('几何点在画布外')
        if self.kind=='polynomial' and not self.coefficients:raise ValueError('函数图缺少系数')
        if self.kind=='bar' and (not self.values or len(self.labels)!=len(self.values)):raise ValueError('统计图标签与数值不匹配')
        if self.kind=='bar' and any(not self.y_range[0]<=v<=self.y_range[1] for v in [0,*self.values]):raise ValueError('统计值在画布外')
        return self


class QuestionFigure(BaseModel):
    """Source crop or reproducible generated drawing attached to a question or option."""
    origin: Literal['source','generated'] = 'source'
    renderer_version: Literal['figure-v1'] = 'figure-v1'
    caption: str = Field(default='',max_length=300)
    option: str = Field(default='',max_length=12)
    required: bool = True
    document_id: str = Field(default='',max_length=80)
    grant_id: str = Field(default='',max_length=80)
    revision: int = Field(default=1,ge=1)
    page: int = Field(default=1,ge=1,le=300)
    bbox: tuple[float,float,float,float] = (0,0,1,1)
    spec: FigureSpec | None = None

    @model_validator(mode='after')
    def check_figure(self):
        """Return this figure after checking normalized source coordinates or a generated spec."""
        import math
        x0,y0,x1,y1=self.bbox
        if any(not math.isfinite(v) or not 0<=v<=1 for v in self.bbox) or x1<=x0 or y1<=y0:raise ValueError('题图裁剪范围无效')
        if self.origin=='generated' and self.spec is None:raise ValueError('生成题图缺少绘图规格')
        if self.origin=='source' and self.spec is not None:raise ValueError('原题图片不能用绘图规格替代')
        return self

    @computed_field
    @property
    def preview(self) -> str:
        """Return a server-derived display URL; input preview strings are ignored by validation."""
        from .figures import preview_uri
        return preview_uri(self)


class MaterialBlock(BaseModel):
    """Shared source material owned by a question; descendants inherit it without copying."""
    kind: Literal['text','table','formula','figure'] = 'text'
    text: str = Field(min_length=1,max_length=15000)
    sources: list[Evidence] = Field(default_factory=list,max_length=30)
    complete: bool = True
    figures: list[QuestionFigure] = Field(default_factory=list,max_length=8)


class AssessmentProfile(BaseModel):
    """Explicit editable assessment targets, not measured difficulty or examination probability."""
    subject: str = Field(default='',max_length=120)
    abilities: list[str] = Field(default_factory=list,max_length=10)
    solution_path: list[str] = Field(default_factory=list,max_length=12)
    difficulty_factors: list[str] = Field(default_factory=list,max_length=10)
    estimated_minutes: float | None = Field(default=None,gt=0,le=180)


class ExamQuestion(BaseModel):
    """Unified question tree; only leaves carry knowledge/score statistics."""
    year: int | None = Field(default=None, ge=1950, le=2100)
    number: str = Field(default='',max_length=80)
    paper_label: str = Field(default='',max_length=160)
    type: QuestionType
    stem: str = Field(min_length=1, max_length=15000)
    score: float | None = Field(default=None, ge=0, le=1000)
    knowledge: list[str] = Field(default_factory=list, max_length=15)
    source: Evidence
    options: dict[str, str] = Field(default_factory=dict)
    sources: list[Evidence] = Field(default_factory=list,max_length=30)
    materials: list[MaterialBlock] = Field(default_factory=list,max_length=20)
    figures: list[QuestionFigure] = Field(default_factory=list,max_length=12)
    assessment: AssessmentProfile = Field(default_factory=AssessmentProfile)
    reference_answer: str = Field(default='', max_length=15000)
    answer_source: Evidence | None = None
    answer_sources: list[Evidence] = Field(default_factory=list,max_length=20)
    rubric: list[Rubric] = Field(default_factory=list, max_length=30)
    children: list['ExamQuestion'] = Field(default_factory=list, max_length=30)
    difficulty: Literal['easy', 'medium', 'hard'] = 'medium'

    @model_validator(mode='after')
    def validate_totals(self):
        """Return this tree after rejecting inconsistent child/rubric totals."""
        if self.score is not None and self.rubric and abs(sum(x.score for x in self.rubric)-self.score)>.01:
            raise ValueError('rubric scores must equal question score')
        if self.children and self.score is not None and all(c.score is not None for c in self.children):
            if abs(sum(c.score for c in self.children)-self.score)>.01:
                raise ValueError('child scores must equal parent score')
        if self.type == 'choice' and not self.children and len(self.options)<2:
            raise ValueError('choice question requires at least two options')
        return self


class Signal(BaseModel):
    """Teacher/PPT signal proposed by a model and confirmed by the user."""
    knowledge: str = Field(min_length=1, max_length=120)
    level: Literal['explicit', 'key', 'mention', 'excluded']
    source: Evidence


class CandidateQuestion(ExamQuestion):
    """Untrusted extraction draft; incomplete options/totals must be checked before entering the trusted question bank."""
    children: list['CandidateQuestion'] = Field(default_factory=list,max_length=30)

    @model_validator(mode='after')
    def validate_totals(self):
        """Return the untrusted draft without certifying business invariants; finalization explicitly validates ExamQuestion."""
        return self


class ExtractionDraft(BaseModel):
    """Model-only draft contract that preserves incomplete questions for visible human correction."""
    year: int | None = Field(default=None,ge=1950,le=2100)
    total_score: float | None = Field(default=None,gt=0,le=1000)
    questions: list[CandidateQuestion] = Field(default_factory=list,max_length=200)
    signals: list[Signal] = Field(default_factory=list,max_length=200)
    warnings: list[str] = Field(default_factory=list,max_length=30)
    answer_fragments: list['AnswerFragment'] = Field(default_factory=list,max_length=200)


class AnswerFragment(BaseModel):
    """Answer-only passage with original numbering and source; does not establish a historical question."""
    label: str = Field(default='',max_length=120)
    question_number: str = Field(default='',max_length=80)
    paper_label: str = Field(default='',max_length=160)
    question_stem: str = Field(default='',max_length=15000)
    year: int | None = Field(default=None,ge=1950,le=2100)
    text: str = Field(min_length=1,max_length=15000)
    answer: str = Field(default='',max_length=15000)
    knowledge: list[str] = Field(default_factory=list,max_length=15)
    source: Evidence


class UnresolvedQuestion(BaseModel):
    """Private untrusted candidate, excluded from statistics/practice until human repair and strict validation."""
    page: int = Field(ge=1)
    stem: str = Field(max_length=15000)
    reason: str = Field(max_length=500)
    candidate: CandidateQuestion


class Extraction(BaseModel):
    """One document's structured extraction with explicit evidence."""
    year: int | None = Field(default=None, ge=1950, le=2100)
    total_score: float | None = Field(default=None, gt=0, le=1000)
    questions: list[ExamQuestion] = Field(default_factory=list, max_length=200)
    signals: list[Signal] = Field(default_factory=list, max_length=200)
    warnings: list[str] = Field(default_factory=list, max_length=30)
    unresolved: list[UnresolvedQuestion] = Field(default_factory=list,max_length=200)
    answer_fragments: list[AnswerFragment] = Field(default_factory=list,max_length=200)
    repairs: list[dict] = Field(default_factory=list,max_length=200)
    repair_summary: dict = Field(default_factory=dict)
    verification: dict = Field(default_factory=dict)
    answer_fragment_scan: dict = Field(default_factory=dict)
    vision_recovery: dict = Field(default_factory=dict)
    page_routing: dict = Field(default_factory=dict)
    extractor_version: str = Field(default='',max_length=40)


class Page(BaseModel):
    """Logical/physical page text; DOCX uses explicit logical page-break boundaries."""
    page: int = Field(ge=1)
    text: str = Field(max_length=100000)
    method: str = 'manual'
    original_text: str = Field(default='',max_length=100000)
    vision: dict = Field(default_factory=dict)
    layout: dict = Field(default_factory=dict)
    quality_features: dict = Field(default_factory=dict)
    routing: dict = Field(default_factory=dict)
    figure_regions: list[list[float]] = Field(default_factory=list,max_length=24)


class DocumentEdit(BaseModel):
    """Optimistic-lock document correction; confirmation publishes these facts."""
    expected_revision: int = Field(ge=1)
    kind: Kind
    year: int | None = Field(default=None, ge=1950, le=2100)
    teacher: str = Field(default='', max_length=120)
    syllabus_version: str = Field(default='', max_length=80)
    trust: float = Field(default=.8, ge=0, le=1)
    complete: bool = False
    paper_key: str = Field(default='', max_length=120)
    total_score: float | None = Field(default=None, gt=0, le=1000)
    pages: list[Page] = Field(max_length=300)
    extraction: Extraction
    confirm: bool = False


class GenerationRequest(BaseModel):
    """Bounded asynchronous answer/variant request."""
    question_id: str
    kind: Literal['answer', 'variant'] = 'variant'
    type: QuestionType = 'short'
    difficulty: Literal['easy', 'medium', 'hard'] = 'medium'
    variation_mode: Literal['consolidation','structure','integrated','integrated_structure'] = 'integrated_structure'


class GenerationSpec(BaseModel):
    """Server-built versioned generation contract; IDs are resolved under course ownership, never trusted from a model."""
    knowledge_point_ids: list[str] = Field(min_length=1,max_length=30)
    question_type: QuestionType
    difficulty: Literal['easy','medium','hard']
    variation_mode: Literal['consolidation','structure','integrated','integrated_structure']
    preserved_structure: list[str] = Field(min_length=1,max_length=10)
    required_changes: list[str] = Field(min_length=1,max_length=10)
    forbidden_changes: list[str] = Field(min_length=1,max_length=10)
    source_question_id: str
    source_document_ids: list[str] = Field(min_length=1,max_length=30)
    difficulty_rule: str = Field(min_length=1,max_length=500)
    source_revision: int|None = None
    problem_families: list[dict] = Field(default_factory=list,max_length=10)
    version: str = 'cross-subject-v1'
    organization: Literal['single','group'] = 'single'
    leaf_count: int = Field(default=1,ge=1,le=30)
    leaf_paths: list[list[int]] = Field(default_factory=list,max_length=30)
    assessment: AssessmentProfile = Field(default_factory=AssessmentProfile)
    course_scope: str = Field(default='',max_length=500)
    verification_requirements: list[str] = Field(default_factory=list,max_length=10)


class AnswerPart(BaseModel):
    """AI solution for one explicit child path; never apply one parent's answer to unrelated subquestions."""
    path: list[int] = Field(min_length=1,max_length=12)
    answer: str = Field(min_length=1,max_length=15000)
    full: str = Field(min_length=1,max_length=15000)
    rubric: list[Rubric] = Field(default_factory=list,max_length=30)


class AnswerBundle(BaseModel):
    """Model-produced answer presentations and scoring rubric."""
    full: str = Field(min_length=1, max_length=15000)
    answer: str = Field(default='',max_length=15000)
    concise: str = Field(min_length=1, max_length=5000)
    mnemonic: str = Field(min_length=1, max_length=3000)
    structure: list[str] = Field(min_length=1, max_length=20)
    solution_steps: list[str] = Field(default_factory=list,max_length=20)
    rubric: list[Rubric] = Field(default_factory=list,max_length=30)
    evidence_ids: list[str] = Field(min_length=1, max_length=20)
    parts: list[AnswerPart] = Field(default_factory=list,max_length=200)


class VariantBundle(BaseModel):
    """Variant plus source references and an independent review contract."""
    question: ExamQuestion
    evidence_ids: list[str] = Field(min_length=1, max_length=20)


class VariantDraft(BaseModel):
    """Generated untrusted variant; deterministic normalization precedes strict ExamQuestion validation."""
    question: CandidateQuestion
    evidence_ids: list[str] = Field(min_length=1,max_length=20)


class IndependentSolution(BaseModel):
    """Blind model solution; useful review evidence, never a deterministic correctness certificate."""
    solvable: bool
    answers: list[str] = Field(min_length=1,max_length=30)
    reasoning: str = Field(min_length=1,max_length=12000)
    ambiguities: list[str] = Field(default_factory=list,max_length=10)


class Review(BaseModel):
    """Independent model quality check; not a proof of correctness."""
    knowledge_match: bool
    clear_answer: bool
    supported: bool
    type_match: bool
    difficulty_match: bool
    novelty_match: bool = True
    explanation: str


class VariantReview(Review):
    """Variant-only independent review must explicitly assess a changed solution method; omission is invalid rather than implicit approval."""
    novelty_match: bool = Field(...)
    structure_change: Literal['parameters','context','target','constraints','method','integration','wording','none','unassessed'] = 'unassessed'
    difficulty_basis: list[str] = Field(default_factory=list,max_length=8)
    ambiguity_notes: str = Field(default='',max_length=500)


class ExamCreate(BaseModel):
    """Exam selection strategy with a server-owned deadline."""
    mode: Literal['historical', 'weighted', 'knowledge']
    document_id: str | None = None
    knowledge_ids: list[str] = Field(default_factory=list, max_length=30)
    count: int = Field(default=5, ge=1, le=30)
    minutes: int = Field(default=30, ge=1, le=180)


class ResponseSave(BaseModel):
    """Optimistic autosave command keyed by frozen exam item UUID."""
    expected_version: int = Field(ge=0)
    responses: dict[str, str] = Field(max_length=100)


class GradePoint(BaseModel):
    """A provisional score for one rubric item."""
    index: int = Field(ge=0)
    awarded: float = Field(ge=0)
    reason: str


class GradeResult(BaseModel):
    """Subjective grading output checked against the frozen rubric."""
    points: list[GradePoint]
    feedback: str


class Weights(BaseModel):
    """Configurable normalized analysis coefficients."""
    F: float = Field(default=.3, ge=0, le=1)
    S: float = Field(default=.3, ge=0, le=1)
    T: float = Field(default=.1, ge=0, le=1)
    E: float = Field(default=.2, ge=0, le=1)
    P: float = Field(default=.1, ge=0, le=1)

    @model_validator(mode='after')
    def validate_sum(self):
        """Return weights if coefficients sum to one; otherwise reject the command."""
        if abs(sum(self.model_dump().values())-1)>.00001:
            raise ValueError('weights must sum to 1')
        return self
