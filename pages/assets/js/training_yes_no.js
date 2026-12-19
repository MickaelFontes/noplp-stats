(function () {
    "use strict";

    const INITIAL_INTRO = 3;
    let activeContainer = null;
    let training = null;

    function element(tagName, className, text) {
        const node = document.createElement(tagName);
        if (className) {
            node.className = className;
        }
        if (text !== undefined) {
            node.textContent = text;
        }
        return node;
    }

    function isBlank(line) {
        return !line || !line.trim().replace(/^¤+|¤+$/g, "").trim();
    }

    function nonEmptyIndices(lines) {
        return lines
            .map((line, index) => (isBlank(line) ? -1 : index))
            .filter((index) => index !== -1);
    }

    function displayLine(line) {
        return line.startsWith("¤") ? line.replace(/^¤+/, "").trim() : line;
    }

    function lineElement(line, text) {
        const node = element("h2", "", text);
        if (line.startsWith("¤")) {
            node.style.fontWeight = "bold";
        }
        return node;
    }

    function button(text, color, action, extraClass) {
        const node = element(
            "button",
            `btn btn-${color}${extraClass ? ` ${extraClass}` : ""}`,
            text
        );
        node.type = "button";
        node.addEventListener("click", action);
        return node;
    }

    function card(children) {
        const result = element("div", "card");
        const body = element("div", "card-body pt-3 p-2 p-lg-3");
        children.forEach((child) => body.appendChild(child));
        result.appendChild(body);
        return result;
    }

    function renderFinal(saveError) {
        const indices = nonEmptyIndices(training.lines);
        const introCount = indices.length > INITIAL_INTRO ? INITIAL_INTRO : 0;
        const guessIndices = indices.slice(introCount);
        const result = element("div", "card");
        const body = element("div", "card-body");
        body.appendChild(element("h4", "", "Résultat final"));
        if (saveError) {
            body.appendChild(element("p", "text-danger", saveError));
        }

        const centered = element("div", "");
        centered.style.display = "flex";
        centered.style.justifyContent = "center";
        const lyrics = element("div", "");
        let guessedIndex = 0;

        training.lines.forEach((line, index) => {
            if (isBlank(line)) {
                lyrics.appendChild(document.createElement("br"));
                return;
            }
            const text = element("div", "", displayLine(line));
            const guessIndex = guessIndices.indexOf(index);
            if (guessIndex !== -1) {
                if (!training.results[guessedIndex]) {
                    text.style.color = "red";
                }
                guessedIndex += 1;
            }
            if (line.startsWith("¤")) {
                text.style.fontWeight = "bold";
            }
            lyrics.appendChild(text);
        });

        centered.appendChild(lyrics);
        body.appendChild(centered);
        result.appendChild(body);
        activeContainer.replaceChildren(result);
    }

    function render() {
        if (!training) {
            activeContainer.replaceChildren(
                element("p", "", "Choisissez une chanson pour commencer.")
            );
            return;
        }
        if (training.error) {
            activeContainer.replaceChildren(
                element("p", "text-danger", training.error)
            );
            return;
        }

        const indices = nonEmptyIndices(training.lines);
        const introCount = indices.length > INITIAL_INTRO ? INITIAL_INTRO : 0;
        if (training.step >= indices.length) {
            const saveError = saveTrainingStats(indices, introCount);
            renderFinal(saveError);
            return;
        }

        const step = training.step;
        const line = training.lines[indices[step]];
        const shownText = displayLine(line);
        const content = [];

        if (step < introCount) {
            content.push(lineElement(line, shownText));
            const actions = element("div", "d-flex justify-content-center");
            actions.appendChild(
                button("Suivant", "primary", () => {
                    training.step += 1;
                    render();
                }, "mt-3")
            );
            content.push(actions);
            activeContainer.replaceChildren(card(content));
            return;
        }

        if (!training.revealed) {
            const words =
                shownText.match(
                    /[\p{L}\p{N}_]+'|[\p{L}\p{N}_]+|[\p{L}\p{N}_]+'[\p{L}\p{N}_]+|[\p{L}\p{N}_]+'/gu
                ) || [];
            const masked = words
                .map((word) => {
                    if (!training.showFirstLetter) {
                        return "____";
                    }
                    if (word.endsWith("'") && word.length === 2) {
                        return word;
                    }
                    return word.length > 1 ? `${word[0]}____` : word;
                })
                .join(" ");
            content.push(lineElement(line, masked));
        } else {
            content.push(lineElement(line, shownText));
        }

        const actions = element(
            "div",
            "mt-3 d-flex justify-content-between flex-wrap gap-2 align-items-center"
        );
        const left = element("div", "d-flex");
        const right = element("div", "d-flex justify-content-end");

        if (step > introCount) {
            left.appendChild(
                button("<-", "secondary", () => {
                    training.step -= 1;
                    if (training.results.length) {
                        training.results.pop();
                    }
                    training.showFirstLetter = false;
                    training.revealed = true;
                    render();
                })
            );
        }

        if (!training.revealed) {
            if (!training.showFirstLetter) {
                right.appendChild(
                    button(
                        "Initiales",
                        "secondary",
                        () => {
                            training.showFirstLetter = true;
                            render();
                        },
                        "me-2"
                    )
                );
            }
            right.appendChild(
                button("Montrer la ligne", "primary", () => {
                    training.revealed = true;
                    render();
                })
            );
        } else {
            right.appendChild(
                button("Non", "danger", () => recordAnswer(false), "me-2 flex-shrink-0")
            );
            right.appendChild(
                button("Oui", "success", () => recordAnswer(true), "flex-shrink-0")
            );
        }

        actions.append(left, right);
        content.push(actions);
        activeContainer.replaceChildren(card(content));
    }

    function recordAnswer(known) {
        training.results.push(known);
        training.step += 1;
        training.showFirstLetter = false;
        training.revealed = false;
        render();
    }

    function saveTrainingStats(indices, introCount) {
        if (training.saved || !training.songTitle || !training.results.length) {
            return "";
        }
        const guessedLines = {};
        indices.slice(introCount).forEach((lineIndex, resultIndex) => {
            if (resultIndex < training.results.length) {
                guessedLines[lineIndex] = training.results[resultIndex];
            }
        });
        const record = {
            song_title: training.songTitle,
            timestamp: new Date().toISOString(),
            guessed_lines: guessedLines,
        };
        let stats;
        try {
            stats = JSON.parse(activeContainer.dataset.trainingStats || "[]");
        } catch (error) {
            console.error("Could not read saved training stats.", error);
            return "Impossible de lire les résultats d'entraînement enregistrés.";
        }
        if (!Array.isArray(stats)) {
            console.error("Saved training stats are not an array.");
            return "Les résultats d'entraînement enregistrés sont invalides.";
        }
        stats.push(record);
        if (typeof window.dash_clientside?.set_props !== "function") {
            console.error("Dash set_props is unavailable; training stats were not saved.");
            return "Impossible d'enregistrer le résultat de cet entraînement.";
        }
        try {
            window.dash_clientside.set_props("user-training-stats", { data: stats });
        } catch (error) {
            console.error("Could not save training stats.", error);
            return "Impossible d'enregistrer le résultat de cet entraînement.";
        }
        training.saved = true;
        return "";
    }

    function loadTraining() {
        const rawData = activeContainer.getAttribute("data-lyrics") || "";
        if (!rawData) {
            training = null;
            render();
            return;
        }
        try {
            const data = JSON.parse(rawData);
            training = {
                songTitle: data.song_title,
                lines: data.lines || [],
                error: data.error,
                step: 0,
                showFirstLetter: false,
                revealed: false,
                results: [],
                saved: false,
            };
            render();
        } catch (error) {
            console.error("Could not read the selected song's lyrics.", error);
            activeContainer.replaceChildren(
                element("p", "text-danger", "Impossible de charger les paroles.")
            );
        }
    }

    function attachToContainer() {
        const container = document.getElementById("training-step");
        if (!container) {
            return false;
        }
        activeContainer = container;
        const observer = new MutationObserver((mutations) => {
            if (mutations.some((mutation) => mutation.attributeName === "data-lyrics")) {
                loadTraining();
            }
        });
        observer.observe(container, {
            attributes: true,
            attributeFilter: ["data-lyrics"],
        });
        loadTraining();
        return true;
    }

    function start() {
        if (attachToContainer()) {
            return;
        }
        const observer = new MutationObserver(() => {
            if (attachToContainer()) {
                observer.disconnect();
            }
        });
        observer.observe(document.body, { childList: true, subtree: true });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start, { once: true });
    } else {
        start();
    }
})();
