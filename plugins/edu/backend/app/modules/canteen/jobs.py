from app.framework.jobs import PeriodicJob

from .ingredient_analysis import run_due_jobs

JOBS = [PeriodicJob("canteen.ingredient_analysis", 60, run_due_jobs)]
