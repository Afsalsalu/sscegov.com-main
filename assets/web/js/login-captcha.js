(function () {
    "use strict";

    function initLoginCaptcha() {
        const refreshButton = document.getElementById("id_captcha_refresh");
        if (!refreshButton) {
            return;
        }

        const widget = refreshButton.closest("[data-login-captcha]");
        const image = widget && widget.querySelector("#id_captcha_image");
        const icon = widget && widget.querySelector(".login-captcha-icon");
        const keyInput = widget && widget.querySelector("#id_captcha_0");
        const answerInput = widget && widget.querySelector("#id_captcha_1");
        const errorMessage = widget && widget.querySelector("[data-captcha-refresh-error]");

        if (!widget || !image || !icon || !keyInput || !answerInput || !errorMessage) {
            return;
        }

        let refreshInFlight = false;

        function setLoading(isLoading) {
            refreshInFlight = isLoading;
            refreshButton.disabled = isLoading;
            refreshButton.setAttribute("aria-busy", String(isLoading));
            widget.classList.toggle("is-loading", isLoading);
        }

        function clearCaptchaValidationState() {
            const field = widget.closest("p");
            if (field) {
                field.querySelectorAll(".errorlist").forEach(function (errorList) {
                    errorList.remove();
                });
            }
            answerInput.setCustomValidity("");
        }

        async function refreshCaptcha() {
            if (refreshInFlight) {
                return;
            }

            setLoading(true);
            errorMessage.textContent = "";

            const refreshUrl = new URL(refreshButton.dataset.refreshUrl, document.baseURI);
            refreshUrl.searchParams.set("key", keyInput.value);
            refreshUrl.searchParams.set("_", String(Date.now()));

            try {
                const response = await fetch(refreshUrl.toString(), {
                    method: "GET",
                    cache: "no-store",
                    credentials: "same-origin",
                    headers: {
                        Accept: "application/json",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                });

                if (!response.ok) {
                    throw new Error("CAPTCHA refresh failed");
                }

                const data = await response.json();
                if (!data.key || !data.image_url) {
                    throw new Error("Invalid CAPTCHA refresh response");
                }

                const imageUrl = new URL(data.image_url, document.baseURI);
                imageUrl.searchParams.set("_", String(Date.now()));
                keyInput.value = data.key;
                image.src = imageUrl.toString();
                answerInput.value = "";
                clearCaptchaValidationState();
                answerInput.focus();
            } catch (error) {
                errorMessage.textContent = "Unable to refresh CAPTCHA. Please try again.";
            } finally {
                setLoading(false);
            }
        }

        refreshButton.addEventListener("click", refreshCaptcha);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initLoginCaptcha);
    } else {
        initLoginCaptcha();
    }
}());
