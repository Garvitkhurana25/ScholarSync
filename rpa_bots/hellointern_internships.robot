*** Settings ***
Documentation     RPA Task: scrapes internship listings from HelloIntern and ingests them into ScholarSync.
Library           SeleniumLibrary
Library           site_parsers.py
Resource          common.resource
Suite Teardown    Close All Browsers

*** Variables ***
${TARGET_URL}          https://www.hellointern.com/internships
${LISTING_SELECTOR}    css=a[href*="/internship"]

*** Test Cases ***
Extract And Save Internships
    Create Api Session
    ${items}=    Scrape HelloIntern Listings
    ${count}=    Get Length    ${items}
    Log To Console    \nCollected ${count} internships from HelloIntern
    IF    ${count} > 0
        Post Ingest Batch    hellointern    ${items}
    END

*** Keywords ***
Scrape HelloIntern Listings
    ${items}=    Create List
    Open Browser    ${TARGET_URL}    chrome
    ${ok}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${LISTING_SELECTOR}    timeout=30s
    IF    not ${ok}
        Log To Console    \nHelloIntern: listing selector not found (blocked / JS not loaded) - posting empty batch
        Close Browser
        RETURN    ${items}
    END
    ${cards}=    Get WebElements    ${LISTING_SELECTOR}
    ${parsed}=    Parse HelloIntern Cards    ${cards}
    ${parsed_count}=    Get Length    ${parsed}
    Log To Console    \nParsed ${parsed_count} internship cards
    ${items}=    Combine Lists    ${items}    ${parsed}
    Close Browser
    RETURN    ${items}
