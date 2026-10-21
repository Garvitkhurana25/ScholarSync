*** Settings ***
Documentation     RPA Task: scrapes internship listings from LinkedIn Jobs and ingests them into ScholarSync.
...               Often login-walled, so the suite degrades to an empty batch.
Library           SeleniumLibrary
Library           site_parsers.py
Resource          common.resource
Suite Teardown    Close All Browsers

*** Variables ***
${TARGET_URL}          https://www.linkedin.com/jobs/search?keywords=internship&location=India
${LISTING_SELECTOR}    css=div.base-card

*** Test Cases ***
Extract And Save Internships
    Create Api Session
    ${items}=    Scrape LinkedIn Listings
    ${count}=    Get Length    ${items}
    Log To Console    \nCollected ${count} internships from LinkedIn
    IF    ${count} > 0
        Post Ingest Batch    linkedin    ${items}
    END

*** Keywords ***
Scrape LinkedIn Listings
    ${items}=    Create List
    Open Browser    ${TARGET_URL}    chrome
    ${ok}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${LISTING_SELECTOR}    timeout=30s
    IF    not ${ok}
        Log To Console    \nLinkedIn: listing selector not found (login wall / blocked) - posting empty batch
        Close Browser
        RETURN    ${items}
    END
    ${cards}=    Get WebElements    ${LISTING_SELECTOR}
    ${parsed}=    Parse LinkedIn Cards    ${cards}
    ${parsed_count}=    Get Length    ${parsed}
    Log To Console    \nParsed ${parsed_count} internship cards
    ${items}=    Combine Lists    ${items}    ${parsed}
    Close Browser
    RETURN    ${items}
