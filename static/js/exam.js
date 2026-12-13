
document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("studentExamForm");
    if (!form) return;

    form.noValidate = true;

    const token = form.dataset.token;
    const examUrl = form.action || `/exam/${encodeURIComponent(token)}`;
    const saveUrl = `/exam/${encodeURIComponent(token)}/save`;
    const eventUrl = `/exam/${encodeURIComponent(token)}/event`;

    const timer = document.getElementById("timer");
    const warning = document.getElementById("tabWarning");
    const warningCount = document.getElementById("switchCount");
    const continueButton = document.getElementById("warningContinue");
    const submitButton = document.getElementById("submitExamButton");

    let remaining = Math.max(
        0,
        Math.ceil(Number(form.dataset.remaining || 0))
    );

    let submissionStarted = false;
    let deadlineReached = false;
    let switches = 0;
    let timerInterval = null;

    let saveQueue = Promise.resolve();
    let eventQueue = Promise.resolve();

    // Redirect to Flask. The backend checks the deadline,
    // finalizes the attempt and displays the confirmation page.
    function redirectToExam() {
        window.location.replace(examUrl);
    }

    // Update the interface during submission.
    function showSubmitting(message) {
        if (timer) {
            timer.textContent = message;
        }

        if (submitButton) {
            submitButton.disabled = true;
            submitButton.textContent = "Submitting...";
        }

        if (warning) {
            warning.style.display = "none";
        }
    }

    // AUTOMATIC SUBMISSION WHEN TIME EXPIRES.
    // Flask finalizes the exam on the next GET request.
    function finishAutomatically() {
        if (submissionStarted) return;

        submissionStarted = true;
        deadlineReached = true;

        clearInterval(timerInterval);

        showSubmitting("Time over — submitting examination...");

        // Wait for pending autosave requests before redirecting.
        saveQueue.then(function () {
            setTimeout(redirectToExam, 500);
        });
    }

    // SAVE ANSWERS IN THE BACKGROUND.
    function saveQuestion(input) {
        if (
            submissionStarted ||
            !input ||
            !input.name.startsWith("q_")
        ) {
            return saveQueue;
        }

        const questionName = input.name;
        const questionId = questionName.substring(2);

        // Capture the current answer selection.
        const selected = [
            ...form.querySelectorAll(
                `input[name="${questionName}"]:checked`
            )
        ].map(function (item) {
            return item.value;
        });

        saveQueue = saveQueue
            .catch(function () {})
            .then(async function () {
                if (submissionStarted) return;

                const response = await fetch(saveUrl, {
                    method: "POST",
                    credentials: "same-origin",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify({
                        question_id: questionId,
                        selected_option_ids: selected
                    })
                });

                // HTTP 410 means the exam is no longer available
                // for autosaving. The backend may already have
                // finalized the exam because the deadline passed.
                if (response.status === 410) {
                    deadlineReached = true;
                    return;
                }

                if (!response.ok) {
                    throw new Error(
                        "Autosave failed: HTTP " + response.status
                    );
                }
            })
            .catch(function (error) {
                console.error("Answer autosave error:", error);
            });

        return saveQueue;
    }

    // Save whenever a student changes an answer.
    form.addEventListener("change", function (event) {
        if (
            event.target.matches('input[name^="q_"]') &&
            !submissionStarted
        ) {
            saveQuestion(event.target);
        }
    });

    // MANUAL SUBMISSION.
    // The normal HTML form POST sends all selected answers to Flask.
    form.addEventListener("submit", function (event) {
        if (submissionStarted) {
            event.preventDefault();
            return;
        }

        submissionStarted = true;

        clearInterval(timerInterval);

        showSubmitting("Submitting examination...");

        // Do not prevent the normal form submission.
        // Flask receives all answers through request.form.
    });

    // TIMER.
    function updateTimer() {
        if (submissionStarted) return;

        remaining = Math.max(0, remaining);

        const minutes = Math.floor(remaining / 60);
        const seconds = remaining % 60;

        if (timer) {
            timer.textContent =
                String(minutes).padStart(2, "0") + ":" +
                String(seconds).padStart(2, "0");
        }

        if (remaining <= 0) {
            finishAutomatically();
            return;
        }

        remaining--;
    }

    updateTimer();
    timerInterval = setInterval(updateTimer, 1000);

    // TAB SWITCH TRACKING.
    async function recordTabSwitch() {
        if (submissionStarted) return;

        try {
            // Finish pending answer saves first.
            await saveQueue;

            if (submissionStarted) return;

            const response = await fetch(eventUrl, {
                method: "POST",
                credentials: "same-origin"
            });

            if (response.status === 410) {
                submissionStarted = true;
                clearInterval(timerInterval);
                redirectToExam();
                return;
            }

            if (!response.ok) {
                throw new Error(
                    "Tab tracking failed: HTTP " + response.status
                );
            }

            const data = await response.json();

            switches = Number(
                data.tab_switch_count || switches + 1
            );

            // Backend has automatically submitted the exam.
            if (data.auto_submitted === true) {
                submissionStarted = true;
                clearInterval(timerInterval);
                redirectToExam();
                return;
            }

            if (switches <= 2 && warning) {
                if (warningCount) {
                    warningCount.textContent =
                        "Warning " + switches +
                        " of 2. Returning to the examination does not reset this count.";
                }

                warning.style.display = "flex";
            }

        } catch (error) {
            console.error("Tab switch tracking error:", error);
        }
    }

    document.addEventListener("visibilitychange", function () {
        if (document.hidden && !submissionStarted) {
            eventQueue = eventQueue
                .catch(function () {})
                .then(recordTabSwitch);
        }
    });

    // CLOSE TAB WARNING.
    if (continueButton) {
        continueButton.addEventListener("click", function () {
            if (warning) {
                warning.style.display = "none";
            }
        });
    }

    // PREVENT RESTORING AN OLD EXAM PAGE.
    window.addEventListener("pageshow", function (event) {
        if (event.persisted) {
            window.location.reload();
        }
    });
});
