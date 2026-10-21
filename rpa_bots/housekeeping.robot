*** Settings ***
Documentation     RPA Tasks 3-5: re-match student profiles and verify application links by running the Django management commands.
Library           Process

*** Variables ***
${PROJECT_DIR}    ${CURDIR}${/}..
${PYTHON}         ${PROJECT_DIR}${/}venv${/}Scripts${/}python.exe

*** Test Cases ***
Re-Match Student Profiles
    Log To Console    \nRunning match_all...
    ${result}=    Run Process    ${PYTHON}    manage.py    match_all    cwd=${PROJECT_DIR}    stdout=STDOUT    stderr=STDOUT
    Should Be Equal As Integers    ${result.rc}    0
    Log To Console    \n${result.stdout}

Verify Application Links
    Log To Console    \nRunning verify_links...
    ${result}=    Run Process    ${PYTHON}    manage.py    verify_links    cwd=${PROJECT_DIR}    stdout=STDOUT    stderr=STDOUT
    Should Be Equal As Integers    ${result.rc}    0
    Log To Console    \n${result.stdout}
