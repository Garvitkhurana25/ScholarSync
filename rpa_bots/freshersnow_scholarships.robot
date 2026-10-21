*** Settings ***
Documentation     Scrapes India-focused scholarship listings from freshersnow.com and ingests them into ScholarSync.
Library           RequestsLibrary
Library           site_parsers.py
Resource          common.resource

*** Variables ***
${SITE_URL}       https://www.freshersnow.com
${LIST_PATH}      /scholarships/
${UA}             Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36

*** Test Cases ***
Extract And Save India Scholarships
    Create Api Session
    ${items}=    Scrape India Scholarships
    ${count}=    Get Length    ${items}
    Log To Console    \nCollected ${count} India scholarships
    Post Ingest Batch    freshersnow    ${items}

*** Keywords ***
Scrape India Scholarships
    Create Session    freshersnow    ${SITE_URL}
    ${headers}=    Create Dictionary    User-Agent=${UA}    Accept=text/html,application/xhtml+xml
    ${resp}=    GET On Session    freshersnow    ${LIST_PATH}    headers=${headers}    expected_status=200
    ${items}=    Parse Freshersnow Scholarships    ${resp.content}
    RETURN    ${items}
