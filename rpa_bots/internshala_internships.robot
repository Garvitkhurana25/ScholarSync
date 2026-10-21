*** Settings ***
Documentation     RPA Tasks 1-2: scrapes internship listings from Internshala and ingests them into ScholarSync.
Library           SeleniumLibrary
Library           site_parsers.py
Resource          common.resource
Suite Teardown    Close All Browsers

*** Variables ***
${TARGET_URL}     https://internshala.com/internships
${MAX_PAGES}      2

*** Test Cases ***
Extract And Save Internships
    Create Api Session
    ${items}=    Scrape Internship Listings
    ${count}=    Get Length    ${items}
    Log To Console    \nCollected ${count} internships
    Post Ingest Batch    internshala    ${items}

*** Keywords ***
Scrape Internship Listings
    ${items}=    Create List
    Open Browser    ${TARGET_URL}    chrome
    Wait Until Element Is Visible    css=a.job-title-href    timeout=30s
    FOR    ${page}    IN RANGE    ${MAX_PAGES}
        ${cards}=    Get WebElements    css=div.individual_internship
        ${parsed}=    Parse Internshala Cards    ${cards}
        ${parsed_count}=    Get Length    ${parsed}
        Log To Console    \nPage ${page + 1}: parsed ${parsed_count} cards
        ${items}=    Combine Lists    ${items}    ${parsed}
        ${has_next}=    Run Keyword And Return Status    Click Element    css=a.next_page
        IF    not ${has_next}    BREAK
        Sleep    2s
    END
    Close Browser
    RETURN    ${items}
