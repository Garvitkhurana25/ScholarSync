*** Settings ***
Documentation     RPA Task: scrapes internship listings from Indeed India and ingests them into ScholarSync.
Library           SeleniumLibrary
Library           site_parsers.py
Resource          common.resource
Suite Teardown    Close All Browsers

*** Variables ***
${TARGET_URL}          https://in.indeed.com/jobs?q=internship&l=India
${LISTING_SELECTOR}    css=a.jcs-JobTitle, a[href*="/rc/clk"], a[href*="/viewjob"]
${NEXT_SELECTOR}       css=a[data-testid="pagination-page-next"]
${MAX_PAGES}           2

*** Test Cases ***
Extract And Save Internships
    Create Api Session
    ${items}=    Scrape Indeed Listings
    ${count}=    Get Length    ${items}
    Log To Console    \nCollected ${count} internships from Indeed
    IF    ${count} > 0
        Post Ingest Batch    indeed    ${items}
    END

*** Keywords ***
Scrape Indeed Listings
    ${items}=    Create List
    Open Browser    ${TARGET_URL}    chrome
    ${ok}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${LISTING_SELECTOR}    timeout=30s
    IF    not ${ok}
        Log To Console    \nIndeed: listing selector not found (blocked / layout changed) - posting empty batch
        Close Browser
        RETURN    ${items}
    END
    FOR    ${page}    IN RANGE    ${MAX_PAGES}
        ${cards}=    Get WebElements    ${LISTING_SELECTOR}
        ${parsed}=    Parse Indeed Cards    ${cards}
        ${parsed_count}=    Get Length    ${parsed}
        Log To Console    \nPage ${page + 1}: parsed ${parsed_count} cards
        ${items}=    Combine Lists    ${items}    ${parsed}
        ${has_next}=    Run Keyword And Return Status    Click Element    ${NEXT_SELECTOR}
        IF    not ${has_next}    BREAK
        Sleep    2s
    END
    Close Browser
    RETURN    ${items}
