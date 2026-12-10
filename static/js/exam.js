
document.addEventListener("DOMContentLoaded", function () {

    const form = document.getElementById("studentExamForm");
    if (!form) return;

    const token = form.dataset.token;
    const timer = document.getElementById("timer");
    const warning = document.getElementById("tabWarning");
    const warningCount = document.getElementById("switchCount");
    const continueButton = document.getElementById("warningContinue");
    const submitButton = document.getElementById("submitExamButton");

    let remaining = Number(form.dataset.remaining || 0);
    let submissionStarted = false;
    let submitting = false;
    let switches = 0;
    let saveQueue = Promise.resolve();
    let eventQueue = Promise.resolve();
    let timerInterval;

    const saveUrl = `/exam/${encodeURIComponent(token)}/save`;
    const eventUrl = `/exam/${encodeURIComponent(token)}/event`;

    // ---------------------------------
    // SAVE ANSWERS
    // ---------------------------------

    async function saveQuestion(input) {

        const questionName = input.name;

        if (!questionName || !questionName.startsWith("q_")) {
            return;
        }

        const questionId = questionName.substring(2);

        const selected = [
            ...form.querySelectorAll(
                `input[name="${questionName}"]:checked`
            )
        ].map(item => item.value);

        const task = async () => {

            if (submitting) return;

            const response = await fetch(saveUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    question_id: questionId,
                    selected_option_ids: selected
                })
            });

            if (!response.ok) {
                throw new Error("Answer autosave failed: " + response.status);
            }
        };

        saveQueue = saveQueue.then(task);
        return saveQueue;
    }

    async function saveAllAnswers() {

        const questionInputs = [
            ...form.querySelectorAll('input[name^="q_"]')
        ];

        const questionNames = [
            ...new Set(questionInputs.map(input => input.name))
        ];

        for (const name of questionNames) {

            const input = form.querySelector(
                `input[name="${name}"]`
            );

            if (input) {
                await saveQuestion(input);
            }
        }

        await saveQueue;
    }

    form.addEventListener("change", function (event) {

        if (
            event.target.matches('input[name^="q_"]') &&
            !submissionStarted
        ) {
            saveQuestion(event.target).catch(error => {
                console.error(error);
            });
        }
    });

    // ---------------------------------
    // SUBMIT EXAMINATION
    // ---------------------------------

    async function submitExam(automatic = false) {

        if (submissionStarted) return;

        submissionStarted = true;

        if (warning) {
            warning.style.display = "none";
        }

        if (timer) {
            timer.textContent = "Saving answers...";
        }

        try {

            // Save every currently selected answer first.
            await saveAllAnswers();

            const finalFormData = new FormData(form);

            submitting = true;
            clearInterval(timerInterval);

            form.querySelectorAll("input, button").forEach(el => {
                el.disabled = true;
            });

            if (timer) {
                timer.textContent = "Submitting...";
            }

            if (submitButton) {
                submitButton.textContent = "Submitting Examination...";
            }

            const response = await fetch(form.action, {
                method: "POST",
                body: finalFormData,
                redirect: "follow"
            });

            if (!response.ok) {
                throw new Error(
                    "Submission failed: " + response.status
                );
            }

            window.location.replace(response.url);

        } catch (error) {

            console.error("Examination submission failed:", error);

            // If automatic submission already happened on the server,
            // the exam page will redirect to the success page.
            try {
                const check = await fetch(window.location.href, {
                    cache: "no-store"
                });

                if (check.ok) {
                    const html = await check.text();

                    if (html.includes("Submission Successful")) {
                        window.location.reload();
                        return;
                    }
                }
            } catch (checkError) {
                console.error(checkError);
            }

            submitting = false;
            submissionStarted = false;

            form.querySelectorAll("input, button").forEach(el => {
                el.disabled = false;
            });

            if (submitButton) {
                submitButton.textContent = "Submit Examination";
            }

            alert(
                automatic
                    ? "Automatic submission could not be confirmed. Please contact the examination administrator."
                    : "Your examination could not be submitted. Please check your connection and try again."
            );
        }
    }

    form.addEventListener("submit", function (event) {

        event.preventDefault();

        if (submissionStarted) return;

        if (!window.confirm(
            "Are you sure you want to submit your examination?"
        )) {
            return;
        }

        submitExam(false);
    });

    // ---------------------------------
    // TIMER
    // ---------------------------------

    function updateTimer() {

        if (submitting || submissionStarted) return;

        const minutes = Math.floor(remaining / 60);
        const seconds = remaining % 60;

        if (timer) {
            timer.textContent =
                String(minutes).padStart(2, "0") + ":" +
                String(seconds).padStart(2, "0");
        }

        if (remaining <= 0) {
            submitExam(true);
            return;
        }

        remaining--;
    }

    timerInterval = setInterval(updateTimer, 1000);
    updateTimer();

    // ---------------------------------
    // TAB SWITCH DETECTION
    // ---------------------------------

    async function recordTabSwitch() {

        if (submissionStarted) return;

        try {

            // Finish pending answer saves before the server
            // potentially finalizes the examination.
            await saveQueue;

            const response = await fetch(eventUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                }
            });

            const data = await response.json();

            if (!response.ok) {
                if (response.status === 410) {
                    submissionStarted = true;
                    window.location.reload();
                    return;
                }

                throw new Error("Tab switch event failed");
            }

            switches = Number(data.tab_switch_count || switches + 1);

            if (data.auto_submitted === true) {

                submissionStarted = true;
                submitting = true;

                clearInterval(timerInterval);

                if (warning) {
                    warning.style.display = "none";
                }

                if (timer) {
                    timer.textContent = "Exam automatically submitted";
                }

                window.location.replace(
                    `/exam/${encodeURIComponent(token)}`
                );

                return;
            }

            // Show warnings only for the first two switches.
            if (switches <= 2) {

                if (warningCount) {
                    warningCount.textContent =
                        "Warning " + switches +
                        " of 2. Returning to the examination does not reset this count.";
                }

                if (warning) {
                    warning.style.display = "flex";
                }
            }

        } catch (error) {
            console.error("Tab switch tracking failed:", error);
        }
    }

    document.addEventListener("visibilitychange", function () {

        if (document.hidden && !submissionStarted) {

            eventQueue = eventQueue.then(recordTabSwitch);

        }
    });

    // ---------------------------------
    // WARNING CONTINUE BUTTON
    // ---------------------------------

    if (continueButton) {

        continueButton.addEventListener("click", function () {

            if (warning) {
                warning.style.display = "none";
            }

        });
    }

    // ---------------------------------
    // PREVENT OLD PAGE RESTORATION
    // ---------------------------------

    window.addEventListener("pageshow", function (event) {

        if (event.persisted) {
            window.location.reload();
        }

    });

});
