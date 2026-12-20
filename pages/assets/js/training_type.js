(function () {
    "use strict";

    let activeData = null;
    let lyricsData = null;

    function element(tagName, text) {
        const node = document.createElement(tagName);
        if (text !== undefined) {
            node.textContent = text;
        }
        return node;
    }

    function punctuationRemoved(text) {
        return text.replace(/[,;:?!\.]/g, "");
    }

    function normalizedWord(word) {
        return word
            .toLowerCase()
            .replace(/[œ]/g, "oe")
            .replace(/[æ]/g, "ae")
            .normalize("NFD")
            .replace(/\p{Diacritic}/gu, "");
    }

    function lyricWords(rawLyrics) {
        const lyrics = punctuationRemoved(
            rawLyrics
                .replace(/¤/g, "")
                .replace(/\([^()]*?\)/gm, "")
                .replace(/\[[^\[\])]*?\]/gm, "")
        );
        return lyrics
            .replace(/\\n/g, " ")
            .split(/ |'|-/)
            .filter((word) => word !== "");
    }

    function formattedLyrics(rawLyrics, totalWords, foundWords) {
        const lineCount = (rawLyrics.match(/\\n/g) || []).length;
        const progress = totalWords ? foundWords / totalWords : 0;
        const lineLimit = Math.floor(lineCount * progress) + 1;
        const selectedLyrics = rawLyrics.split("\\n").slice(0, lineLimit).join("\\n");

        return selectedLyrics.split("\\n\\n").map((paragraph) => {
            const node = element("p");
            paragraph.split("\\n").forEach((line, index) => {
                if (index) {
                    node.appendChild(document.createElement("br"));
                }
                if (line.startsWith("¤")) {
                    node.appendChild(element("b", line.slice(1)));
                } else {
                    node.appendChild(document.createTextNode(line));
                }
            });
            return node;
        });
    }

    function renderVerifiedLyrics(paragraphs) {
        const verified = document.getElementById("verified-lyrics");
        const collapsed = document.getElementById("collasped-verified-lyrics");
        if (!verified || !collapsed) {
            return;
        }

        verified.replaceChildren(...paragraphs);
        const body = element("div");
        body.className = "card-body";
        body.style.display = "flex";
        body.style.justifyContent = "center";
        const content = element("div");
        paragraphs.forEach((paragraph) => content.appendChild(paragraph.cloneNode(true)));
        body.appendChild(content);
        collapsed.replaceChildren(body);
    }

    function setProgress(value) {
        const progress = document.getElementById("user-lyrics-progress");
        const bar = progress?.querySelector(".progress-bar");
        if (bar) {
            bar.style.width = `${value}%`;
            bar.setAttribute("aria-valuenow", String(value));
        }
    }

    function render() {
        const input = document.getElementById("user-lyrics");
        const message = document.getElementById("verified-lyrics");
        const userText = input?.value || "";
        if (!message) {
            return;
        }
        if (!userText) {
            message.replaceChildren();
            renderVerifiedLyrics([]);
            setProgress(0);
            return;
        }
        if (!lyricsData || lyricsData.error) {
            message.replaceChildren(
                element("p", lyricsData?.error || "Choisissez une chanson.")
            );
            renderVerifiedLyrics([]);
            setProgress(0);
            return;
        }

        const punctuationFreeUserText = punctuationRemoved(userText);
        const userWords = punctuationFreeUserText
            .replace(/\n/g, " ")
            .split(/ |'|-/)
            .filter((word) => word !== "");
        const expectedWords = lyricWords(lyricsData.lyrics);
        let foundWords = 0;
        let errorMessage = null;
        let tooManyWords = false;

        for (let index = 0; index < userWords.length; index += 1) {
            if (index >= expectedWords.length) {
                foundWords = expectedWords.length;
                tooManyWords = true;
                errorMessage =
                    "⛔ Erreur, vous avez tapé plus de mots que les paroles attendues.";
                break;
            }
            if (normalizedWord(userWords[index]) !== normalizedWord(expectedWords[index])) {
                foundWords = index + 1;
                errorMessage = `⛔ Erreur, paroles tapées incorrectes: ${userWords
                    .slice(0, index + 1)
                    .slice(-5)
                    .join(" ")}`;
                break;
            }
            foundWords = index + 1;
        }

        if (!errorMessage) {
            foundWords += 1;
        }
        const percentage = expectedWords.length
            ? Math.floor((foundWords / expectedWords.length) * 100)
            : 0;
        setProgress(percentage);
        renderVerifiedLyrics(
            formattedLyrics(lyricsData.lyrics, expectedWords.length, foundWords)
        );

        if (!errorMessage) {
            message.replaceChildren(element("p", "✅ Tous les mots tapés sont valides !"));
        } else if (tooManyWords) {
            message.replaceChildren(element("p", errorMessage));
        } else {
            const entered = element("p", errorMessage);
            const expected = element(
                "p",
                `Paroles attendues: ${expectedWords
                    .slice(0, foundWords)
                    .slice(-5)
                    .join(" ")}`
            );
            message.replaceChildren(entered, document.createElement("br"), expected);
        }
    }

    function loadLyrics() {
        const rawData = activeData?.getAttribute("data-lyrics") || "";
        if (!rawData) {
            lyricsData = null;
        } else {
            try {
                lyricsData = JSON.parse(rawData);
            } catch (error) {
                console.error("Could not read the selected song's lyrics.", error);
                lyricsData = { error: "Impossible de charger les paroles." };
            }
        }
        render();
    }

    function attach() {
        activeData = document.getElementById("training-type-data");
        const input = document.getElementById("user-lyrics");
        if (!activeData || !input) {
            return false;
        }

        input.addEventListener("input", render);
        const observer = new MutationObserver((mutations) => {
            if (mutations.some((mutation) => mutation.attributeName === "data-lyrics")) {
                loadLyrics();
            }
        });
        observer.observe(activeData, {
            attributes: true,
            attributeFilter: ["data-lyrics"],
        });
        loadLyrics();
        return true;
    }

    function start() {
        if (attach()) {
            return;
        }
        const observer = new MutationObserver(() => {
            if (attach()) {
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
