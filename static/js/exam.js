
document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("studentExamForm");
    if (!form) return;
    form.noValidate = true;

    const token = form.dataset.token;
    const timer = document.getElementById("timer");
    const warning = document.getElementById("tabWarning");
    const warningCount = document.getElementById("switchCount");
    const continueButton = document.getElementById("warningContinue");
    const submitButton = document.getElementById("submitExamButton");

    let remaining = Math.max(
        0,
        Math.floor(Number(form.dataset.remaining || 0))
    );

    let submissionStarted = false;
    let switches = 0;
    let saveQueue = Promise.resolve();
    let eventQueue = Promise.resolve();
    let timerInterval = null;

    const saveUrl = `/exam/${encodeURIComponent(token)}/save`;
    const eventUrl = `/exam/${encodeURIComponent(token)}/event`;

    // SAVE ANSWERS IN THE BACKGROUND
    function saveQuestion(input) {
        if (submissionStarted || !input.name.startsWith("q_")) return;

        const questionName = input.name;
        const questionId = questionName.substring(2);

        const selected = [
            ...form.querySelectorAll(
                `input[name="${questionName}"]:checked`
            )
        ].map(item => item.value);

        saveQueue = saveQueue
            .catch(() => {})
            .then(async () => {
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

                // The server may reject autosave after the deadline.
                // Final submission sends the complete form separately.
                if (response.status === 410) return;

                if (!response.ok) {
                    throw new Error("Autosave failed: " + response.status);
                }
            });

        saveQueue = saveQueue.catch(error => {
            console.error("Answer autosave error:", error);
        });

        return saveQueue;
    }

    form.addEventListener("change", function (event) {
        if (
            event.target.matches('input[name^="q_"]') &&
            !submissionStarted
        ) {
            saveQuestion(event.target);
        }
    });

    // ONE SUBMISSION PATH FOR BOTH MANUAL AND AUTOMATIC SUBMISSION.
    // Do not prevent the browser's normal form POST.
    form.addEventListener("submit", function (event) {
        if (submissionStarted) {
            event.preventDefault();
            return;
        }

        submissionStarted = true;
        clearInterval(timerInterval);

        if (warning) {
            warning.style.display = "none";
        }

        if (timer) {
            timer.textContent = "Submitting examination...";
        }

        if (submitButton) {
            submitButton.disabled = true;
            submitButton.textContent = "Submitting Examination...";
        }

        // The browser now sends all selected answers directly to Flask.
    });

    // TIMER
    

// TIMER — AUTOMATIC PAGE REFRESH AT ZERO
let refreshStarted = false;

function updateTimer() {
    if (submissionStarted || refreshStarted) return;

    remaining = Math.max(0, remaining);

    const minutes = Math.floor(remaining / 60);
    const seconds = remaining % 60;

    if (timer) {
        timer.textContent =
            String(minutes).padStart(2, "0") + ":" +
            String(seconds).padStart(2, "0");
    }

    if (remaining <= 0) {
        refreshStarted = true;
        submissionStarted = true;

        clearInterval(timerInterval);

        if (timer) {
            timer.textContent = "Time over — submitting...";
        }

        if (submitButton) {
            submitButton.disabled = true;
            submitButton.textContent = "Submitting...";
        }

        // Wait for pending answer autosaves before refreshing.
        saveQueue.finally(function () {
            setTimeout(function () {
                window.location.replace(window.location.href);
        }, 1200);
    });

    return;
    }

    remaining--;
}

updateTimer();
timerInterval = setInterval(updateTimer, 1000);


    // TAB SWITCH TRACKING
    async function recordTabSwitch() {
        if (submissionStarted) return;

        try {
            await saveQueue.catch(() => {});

            if (submissionStarted) return;

            const response = await fetch(eventUrl, {
                method: "POST",
                credentials: "same-origin"
            });

            if (response.status === 410) {
                window.location.replace(form.action);
                return;
            }

            if (!response.ok) {
                throw new Error("Tab switch tracking failed");
            }

            let data = {};
            try {
                data = await response.json();
            } catch (_) {}

            switches = Number(
                data.tab_switch_count || switches + 1
            );

            if (data.auto_submitted === true) {
                window.location.replace(form.action);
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
                .catch(() => {})
                .then(recordTabSwitch);
        }
    });

    // CLOSE THE ON-PAGE TAB WARNING
    if (continueButton) {
        continueButton.addEventListener("click", function () {
            if (warning) {
                warning.style.display = "none";
            }
        });
    }

    // PREVENT RESTORING A STALE EXAM PAGE
    window.addEventListener("pageshow", function (event) {
        if (event.persisted) {
            window.location.reload();
        }
    });
});
