import re
from rest_framework import viewsets
from .models import Opportunity
from .serializers import OpportunitySerializer
from django.http import JsonResponse
import pdfplumber
from rest_framework.decorators import api_view
from rest_framework.response import Response


class OpportunityViewSet(viewsets.ModelViewSet):
    """
    CRUD for opportunities. Readable by anyone; writes require a logged-in
    user (DRF default). The RPA bots use POST /api/ingest/ instead, which
    runs cleaning, dedup and matching.
    """
    queryset = Opportunity.objects.all()
    serializer_class = OpportunitySerializer


def resume_fetch_view(request):
    # TODO: Add your actual logic for fetching the resume here
    return JsonResponse({"status": "success", "message": "Resume fetch endpoint is active."})


@api_view(['POST'])
def parse_resume(request):
    file = request.FILES.get('resume')
    if not file:
        return Response({"error": "No file uploaded"}, status=400)

    text = ""
    with pdfplumber.open(file) as pdf:
        for page in pdf.pages:
            text += page.extract_text() + "\n"

    # Extraction Logic (Basic Examples)
    # 1. Email via Regex
    email_match = re.search(r'[\w\.-]+@[\w\.-]+', text)
    email = email_match.group(0) if email_match else ""

    # 2. Skills via Keyword Matching
    tech_keywords = ["python", "react", "django", "data science", "marketing", "civil engineering"]
    found_skills = [skill for skill in tech_keywords if skill.lower() in text.lower()]

    # Note: Extracting Names, Institutions, and Majors reliably often requires 
    # NLP libraries like spaCy (Entity Recognition) or an LLM API.
    
    return Response({
        "email": email,
        "fullName": "", # Integrate NLP for name extraction
        "institution": "", 
        "course": "",
        "skills": ", ".join(found_skills),
        "opportunityTypes": "Scholarship, Internship" # Default assumption
    })