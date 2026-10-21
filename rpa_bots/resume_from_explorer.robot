*** Settings ***
Documentation     RPA task: grab the newest resume from the configured folder(s)
...               (resume_sources.json, written by the web UI - falls back to the
...               Desktop) through the Windows File Explorer UI and upload it to
...               ScholarSync. The bot logs in with the Django session key that
...               the run-bot endpoint writes, so no portal password is needed.
...
...               Prerequisites:
...               - Django backend + Vite frontend running (double-click start.bat)
...               - A resume (.pdf or .docx) in a configured folder
...
...               Run:  venv\Scripts\python.exe -m robot rpa_bots\resume_from_explorer.robot
Library           SeleniumLibrary
Library           OperatingSystem
Library           Collections
Library           windows_explorer.py
Suite Setup       Prepare Suite
Suite Teardown    Close All Browsers

*** Variables ***
${APP_URL}         http://localhost:5173
${CONFIG_PATH}     ${CURDIR}/resume_sources.json
${DESKTOP}         %{USERPROFILE}\Desktop
${SESSION_KEY}     ${EMPTY}
${CSRF_TOKEN}      ${EMPTY}
${FOLDERS}         ['${DESKTOP}']

*** Test Cases ***
Grab Resume From Folders And Upload
    [Documentation]    Picks the newest resume across the configured folder(s),
    ...                grabs it from a real File Explorer window, then uploads it
    ...                by setting the file input directly on the Profile page.
    Log To Console    \nScanning folders: ${FOLDERS}
    ${path}=    Find Latest Resume In Folders    ${FOLDERS}
    Log To Console    \nPicked resume: ${path}
    ${resume_dir}=    Get Parent Dir    ${path}
    Open File Explorer    ${resume_dir}
    ${grabbed}=    Grab File Path In Explorer    ${path}
    Close File Explorer
    Log To Console    \nGrabbed from Explorer: ${grabbed}
    Upload Resume Via Profile    ${grabbed}

*** Keywords ***
Prepare Suite
    Load Resume Config

Load Resume Config
    ${config}=    Load Resume Config File    ${CONFIG_PATH}
    Set Suite Variable    ${FOLDERS}    ${config['folders']}
    
    # Grab Session ID
    ${session_key}=    Get From Dictionary    ${config}    session_key    ${EMPTY}
    Set Suite Variable    ${SESSION_KEY}    ${session_key}
    
    # Grab CSRF Token
    ${csrf_token}=     Get From Dictionary    ${config}    csrf_token     ${EMPTY}
    Set Suite Variable    ${CSRF_TOKEN}     ${csrf_token}
    
    IF    '${SESSION_KEY}' == '${EMPTY}' or '${CSRF_TOKEN}' == '${EMPTY}'
        Fail    resume_sources.json is missing authentication tokens - start the fetch from the Profile page.
    END
    Log To Console    \nResume folders: ${FOLDERS}

Upload Resume Via Profile
    [Arguments]    ${resume_path}
    Open Browser    ${APP_URL}    chrome
    
    # Inject BOTH cookies into the browser before navigating to bypass authentication
    Add Cookie    sessionid    ${SESSION_KEY}    path=/
    Add Cookie    csrftoken    ${CSRF_TOKEN}     path=/
    
    Go To    ${APP_URL}/profile
    Wait Until Element Is Visible    css=input[type=file]    timeout=20s
    # ChromeDriver rejects element clicks on <input type=file>, so set the file
    # directly (fires the SPA's onChange) instead of driving a native dialog.
    Choose File    css=input[type=file]    ${resume_path}
    Wait Until Element Is Enabled    xpath=//button[contains(text(),'Upload Resume')]    timeout=20s
    Click Element    xpath=//button[contains(text(),'Upload Resume')]
    Wait Until Page Contains    uploaded and processed    timeout=30s