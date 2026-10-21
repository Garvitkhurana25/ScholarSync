*** Settings ***
Documentation     One-click internship application (public forms only).
...               Launched by the backend:  robot --variable APPLICATION_ID:7 rpa_bots/auto_apply.robot
...               (set APPLICATION_RUNNER=robot in the Django environment), or by hand for debugging.
...
...               Fills the form, validates it and reports to the backend. The backend then either
...               waits for the student's approval or - when "Require confirmation" is OFF -
...               sends the submit command, which Wait For Commands carries out.
...               CAPTCHA / login / bot checks are never bypassed: they end the run as BLOCKED.
Library           rpa_bots.application.robot_library.ApplicationKeywords
Suite Setup       Log    Starting auto apply for application ${APPLICATION_ID}
Test Teardown     Close Application Session

*** Variables ***
${APPLICATION_ID}    ${EMPTY}

*** Test Cases ***
Apply To Internship
    [Documentation]    Open, detect, fill, validate, report - then wait for approval to submit.
    Run Keyword If    '${APPLICATION_ID}' == ''    Fail    Pass --variable APPLICATION_ID:<id>
    Start Application Session    ${APPLICATION_ID}
    Open Application Page
    Detect Application Form
    Fill Student Information
    Upload Resume
    Fill Application Questions
    Validate Form
    Capture Screenshot    form_filled
    Save Application Result
    Wait For Commands
