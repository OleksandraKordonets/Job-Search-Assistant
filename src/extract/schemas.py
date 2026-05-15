from typing import List, Optional
from pydantic import BaseModel, Field


class SalaryRange(BaseModel):
    min_salary: Optional[float] = None
    max_salary: Optional[float] = None
    currency: Optional[str] = None
    period: Optional[str] = None  # yearly, hourly, monthly


class CompanyResearch(BaseModel):
    industry: Optional[str] = None
    company_size: Optional[str] = None
    recent_news: List[str] = Field(default_factory=list)
    culture_signals: List[str] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)


class JobPostingData(BaseModel):
    source_file: str
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    location: Optional[str] = None
    remote_status: Optional[str] = None
    required_skills: List[str] = Field(default_factory=list)
    preferred_skills: List[str] = Field(default_factory=list)
    experience_years: Optional[str] = None
    seniority: Optional[str] = None
    education_requirements: Optional[str] = None
    salary_range: Optional[SalaryRange] = None
    responsibilities: List[str] = Field(default_factory=list)
    company_research: Optional[CompanyResearch] = None


class ResumeWorkExperience(BaseModel):
    role: Optional[str] = None
    company: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    duration: Optional[str] = None
    responsibilities: List[str] = Field(default_factory=list)
    achievements: List[str] = Field(default_factory=list)


class ResumeEducation(BaseModel):
    degree: Optional[str] = None
    institution: Optional[str] = None
    dates: Optional[str] = None
    coursework: List[str] = Field(default_factory=list)


class ResumeCertification(BaseModel):
    name: Optional[str] = None
    issuer: Optional[str] = None
    date: Optional[str] = None


class ResumeProject(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    technologies: List[str] = Field(default_factory=list)
    outcomes: List[str] = Field(default_factory=list)


class ResumeData(BaseModel):
    source_file: str
    hard_skills: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    work_experience: List[ResumeWorkExperience] = Field(default_factory=list)
    education: List[ResumeEducation] = Field(default_factory=list)
    certifications: List[ResumeCertification] = Field(default_factory=list)
    projects: List[ResumeProject] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    summary: Optional[str] = None
