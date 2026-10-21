*** Settings ***
Documentation     RPA Task: scrapes internship listings from Naukri and ingests them into ScholarSync.
...               May hit an anti-bot interstitial, so the suite degrades to an empty batch.
Library           SeleniumLibrary
Library           site_parsers.py
Resource          common.resource
Suite Teardown    Close All Browsers

*** Variables ***
${TARGET_URL}          https://www.naukri.com/internship-jobs
${LISTING_SELECTOR}    css=a[href*="/job-listings/"]

*** Test Cases ***
Extract And Save Internships
    Create Api Session
    ${items}=    Scrape Naukri Listings
    ${count}=    Get Length    ${items}
    Log To Console    \nCollected ${count} internships from Naukri
    IF    ${count} > 0
        Post Ingest Batch    naukri    ${items}
    END

*** Keywords ***
Scrape Naukri Listings
    ${items}=    Create List
    Open Browser    ${TARGET_URL}    chrome
    ${ok}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${LISTING_SELECTOR}    timeout=30s
    IF    not ${ok}
        Log To Console    \nNaukri: listing selector not found (anti-bot / blocked) - posting empty batch
        Close Browser
        RETURN    ${items}
    END
    ${cards}=    Get WebElements    ${LISTING_SELECTOR}
    ${parsed}=    Parse Naukri Cards    ${cards}
    ${parsed_count}=    Get Length    ${parsed}
    Log To Console    \nParsed ${parsed_count} internship cards
    ${items}=    Combine Lists    ${items}    ${parsed}
    Close Browser
    RETURN    ${items}
