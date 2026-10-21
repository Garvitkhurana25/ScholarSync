*** Settings ***
Documentation     Shared keywords and variables for ScholarSync RPA suites.
Library           RequestsLibrary
Library           Collections

*** Variables ***
${API_URL}        http://127.0.0.1:8000
${INGEST_PATH}    /api/ingest/
${SESSION}        scholarsync_api

*** Keywords ***
Create Api Session
    Create Session    ${SESSION}    ${API_URL}

Post Ingest Batch
    [Arguments]    ${source}    ${items}
    ${payload}=    Create Dictionary    source=${source}    items=${items}
    ${resp}=    POST On Session    ${SESSION}    ${INGEST_PATH}    json=${payload}    expected_status=any
    Log To Console    \nIngest response ${resp.status_code}: ${resp.text}
    RETURN    ${resp}
