"""RPA ingest endpoint: receives scraped batches, cleans, stores and matches."""
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from api.services.ingest import ingest_batch
from api.services.matching import match_new_opportunity


@api_view(['POST'])
@permission_classes([AllowAny])
def ingest_view(request):
    """Accept either {"source": ..., "items": [...]} or a bare list."""
    data = request.data
    if isinstance(data, dict) and 'items' in data:
        source = data.get('source') or ''
        items = data.get('items') or []
    elif isinstance(data, list):
        source = request.headers.get('X-Source', '')
        items = data
    else:
        return Response(
            {'error': 'expected {"source": ..., "items": [...]}'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not items:
        return Response({'error': 'items is empty'}, status=status.HTTP_400_BAD_REQUEST)

    result = ingest_batch(source, items)

    # Trigger matching + alerts for everything that was actually new.
    for opportunity in result['saved']:
        match_new_opportunity(opportunity)

    run = result['run']
    summary = {
        'source': run.source,
        'records_found': run.records_found,
        'records_saved': run.records_saved,
        'duplicates_skipped': run.duplicates_skipped,
        'errors': run.errors,
        'run_id': run.pk,
        'error_details': result['errors'][:20],
    }
    response_status = status.HTTP_201_CREATED if result['saved'] else status.HTTP_200_OK
    return Response(summary, status=response_status)
