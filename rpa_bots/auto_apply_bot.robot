*** Settings ***
Documentation     Automated application submission bot for ScholarSync.
Library           SeleniumLibrary

*** Variables ***
${BROWSER}              chrome
${SCHOLARSHIP_URL}      http://localhost:5173/external-app/scholarship
${INTERNSHIP_URL}       http://localhost:5173/external-app/internship

*** Test Cases ***
Auto-Apply For State Scholarship
    [Documentation]    Fills and submits the mock scholarship form using element IDs.
    Open Browser    ${SCHOLARSHIP_URL}    ${BROWSER}
    Maximize Browser Window
    
    # Inject data using ID locators
    Input Text      id:applicant-name     Garvit
    Input Text      id:applicant-email    garvit@university.edu
    Input Text      id:applicant-gpa      3.85
    
    # Submit and verify success message appears
    Click Button    id:submit-scholarship
    Wait Until Element Is Visible    id:success-message    timeout=5s
    Element Text Should Be           id:success-message    Application Submitted Successfully!
    
    [Teardown]    Close Browser

Auto-Apply For TechCorp Internship
    [Documentation]    Fills and submits the mock internship form using element names.
    Open Browser    ${INTERNSHIP_URL}    ${BROWSER}
    Maximize Browser Window
    
    # Inject data using Name locators
    Input Text      name:first_name       Garvit
    Input Text      name:last_name        Developer
    Input Text      name:github_link      https://github.com/garvit-dev
    
    # Submit and verify success message appears
    Click Button    name:apply_btn
    Wait Until Element Is Visible    id:success-message    timeout=5s
    Element Text Should Be           id:success-message    Internship Application Received!
    
    [Teardown]    Close Browser