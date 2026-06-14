"""
AI service for performance reviews — via OpenRouter (OpenAI-compatible API).

Works from Uzbekistan (unlike Gemini free tier). Three functions:
- suggest_kpis(employee)       -> AI generates role-appropriate KPIs
- score_review(review, text)   -> AI fills in KPI scores from manager's narrative
- generate_summary(review)     -> AI writes a final review summary paragraph
"""

import json
import logging
import os
import re

from openai import OpenAI

logger = logging.getLogger(__name__)


# ===========================================================================
# Configuration
# ===========================================================================

# Pick any model from https://openrouter.ai/models
#   'google/gemini-2.0-flash-001'        (cheap, fast)
#   'meta-llama/llama-3.3-70b-instruct'  (strong, low cost)
#   'deepseek/deepseek-chat'             (very cheap, capable)
MODEL_NAME = os.environ.get('AI_MODEL', 'openai/gpt-oss-120b:free')

_api_key = os.environ.get('OPENROUTER_API_KEY', '')
_client = None

if _api_key:
    _client = OpenAI(
        base_url='https://openrouter.ai/api/v1',
        api_key=_api_key,
    )
else:
    logger.warning('OPENROUTER_API_KEY not set — AI features will not work.')


def _get_client():
    if not _client:
        raise RuntimeError(
            'OPENROUTER_API_KEY environment variable not set. '
            'Add it to your .env file at the project root.'
        )
    return _client


def _complete(prompt):
    """Send a single prompt, return the model's text response."""
    client = _get_client()
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{'role': 'user', 'content': prompt}],
        extra_headers={
            'HTTP-Referer': 'http://localhost:8000',
            'X-Title': 'HR App',
        },
    )
    return response.choices[0].message.content or ''


def _extract_json(text):
    """Models sometimes wrap JSON in ```json ... ``` fences. Strip and parse."""
    text = text.strip()
    text = re.sub(r'^```(?:json)?\s*', '', text)
    text = re.sub(r'\s*```$', '', text)
    return json.loads(text)


# ===========================================================================
# 1. Suggest KPIs
# ===========================================================================

def suggest_kpis(employee, focus_areas=None):
    position = employee.position.title if employee.position else 'Employee'
    department = employee.department.name if employee.department else 'General'
    is_manager = getattr(employee.user, 'is_manager', False)

    focus_str = ''
    if focus_areas:
        focus_str = f'\nFocus areas to emphasize: {", ".join(focus_areas)}'

    prompt = f"""You are an experienced HR consultant designing a performance review.

Generate 5-8 specific, measurable KPIs for this employee:

- Position: {position}
- Department: {department}
- Role type: {"Manager / Team Lead" if is_manager else "Individual contributor"}{focus_str}

Requirements:
1. Specific and measurable (avoid vague terms like "be a good team player")
2. Realistic for a quarterly review period
3. Has a concrete target with numbers, percentages, or counts where possible
4. Suggested weight is a percentage (5-25%), with all weights summing to ~100

Return ONLY a valid JSON array, no other text, no markdown. Format:
[
  {{
    "title": "Short KPI name (max 60 chars)",
    "description": "1-2 sentence explanation",
    "weight": 15,
    "target": "Concrete measurable target"
  }}
]
"""

    text = _complete(prompt)

    try:
        kpis = _extract_json(text)
        if not isinstance(kpis, list):
            raise ValueError('AI response was not a JSON array')

        validated = []
        for k in kpis:
            if not isinstance(k, dict):
                continue
            title = str(k.get('title', '')).strip()[:200]
            description = str(k.get('description', '')).strip()
            try:
                weight = int(k.get('weight', 10))
            except (TypeError, ValueError):
                weight = 10
            target = str(k.get('target', '')).strip()[:100]
            if not title:
                continue
            validated.append({
                'title': title,
                'description': description,
                'weight': max(1, min(100, weight)),
                'target': target,
            })
        return validated
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f'Failed to parse AI KPI response: {e}\nResponse: {text[:500]}')
        return []


# ===========================================================================
# 2. Score Review from Feedback
# ===========================================================================

def score_review(review, feedback_text=None):
    feedback = feedback_text or review.manager_feedback
    if not feedback or not feedback.strip():
        return {}

    kpis = list(review.kpis.all())
    if not kpis:
        return {}

    kpi_list = '\n'.join([
        f'- ID {k.id}: "{k.title}" (weight {k.weight}%, target: {k.target or "n/a"})'
        for k in kpis
    ])

    prompt = f"""You are scoring an employee performance review.

Employee: {review.employee.user.full_name}
Position: {review.employee.position.title if review.employee.position else 'Employee'}

KPIs to score:
{kpi_list}

Manager's narrative feedback:
"{feedback}"

For each KPI, infer a fair score from 0 to 10:
- 9-10: exceeded expectations
- 7-8:  met expectations well
- 5-6:  partially met
- 3-4:  fell short
- 0-2:  serious concerns

If the narrative doesn't address a KPI, score 5 (neutral).

Return ONLY a valid JSON object, no markdown:
{{
  "scores": [
    {{"kpi_id": 1, "score": 8.5, "justification": "1-2 sentence reasoning"}}
  ]
}}
"""

    text = _complete(prompt)

    try:
        parsed = _extract_json(text)
        scores_list = parsed.get('scores', []) if isinstance(parsed, dict) else []

        result = {}
        for s in scores_list:
            if not isinstance(s, dict):
                continue
            try:
                kpi_id = int(s.get('kpi_id'))
                score = float(s.get('score', 0))
                score = max(0.0, min(10.0, score))
                justification = str(s.get('justification', '')).strip()
                result[kpi_id] = {'score': score, 'justification': justification}
            except (TypeError, ValueError):
                continue
        return result
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f'Failed to parse AI score response: {e}\nResponse: {text[:500]}')
        return {}


# ===========================================================================
# 3. Generate Summary
# ===========================================================================

def generate_summary(review):
    kpis = list(review.kpis.all())
    kpi_summary = '\n'.join([
        f'- {k.title}: scored {k.score}/10 (weight {k.weight}%)'
        for k in kpis
    ])

    overall = review.compute_overall_score()

    prompt = f"""Write a professional 2-3 paragraph performance review summary.

Employee: {review.employee.user.full_name}
Position: {review.employee.position.title if review.employee.position else 'Employee'}
Department: {review.employee.department.name if review.employee.department else 'N/A'}
Review period: {review.cycle.name}
Overall weighted score: {overall}/10

KPI scores:
{kpi_summary}

Manager's feedback:
"{review.manager_feedback or '(none provided)'}"

Write the summary in a balanced, constructive tone. Highlight strengths,
acknowledge areas for improvement, and end with one clear development suggestion.
Plain prose only, no bullet points, no markdown, no headings.
"""

    return _complete(prompt).strip()