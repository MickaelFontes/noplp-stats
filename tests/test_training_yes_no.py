import json
from urllib.parse import quote, urljoin

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


def test_yes_no_training_runs_in_browser(browser, live_server):
    song_title = "2 be 3"
    browser.get(urljoin(live_server, f"/training/yes_no/{quote(song_title, safe='')}"))

    wait = WebDriverWait(browser, 20)
    container = wait.until(lambda driver: driver.find_element(By.ID, "training-step"))
    wait.until(
        lambda driver: driver.execute_script(
            "return Boolean(arguments[0].dataset.lyrics);", container
        )
    )
    lyrics_data = json.loads(container.get_attribute("data-lyrics"))
    non_empty_lines = [line for line in lyrics_data["lines"] if line.strip().strip("¤")]
    assert lyrics_data["song_title"] == song_title

    update_requests_before = browser.execute_script("""
        return performance.getEntriesByType("resource")
            .filter((entry) => entry.name.includes("/_dash-update-component"))
            .length;
        """)

    for expected_line in non_empty_lines[:3]:
        wait.until(
            lambda driver, expected_line=expected_line: driver.find_element(
                By.CSS_SELECTOR, "#training-step h2"
            ).text
            == expected_line.lstrip("¤").strip()
        )
        wait.until(
            EC.element_to_be_clickable(
                (
                    By.XPATH,
                    "//*[@id='training-step']//button[normalize-space()='Suivant']",
                )
            )
        ).click()

    expected_guess_line = non_empty_lines[3].lstrip("¤").strip()
    wait.until(
        lambda driver: "____"
        in driver.find_element(By.CSS_SELECTOR, "#training-step h2").text
    )
    wait.until(
        EC.element_to_be_clickable(
            (
                By.XPATH,
                "//*[@id='training-step']//button[normalize-space()='Montrer la ligne']",
            )
        )
    ).click()
    wait.until(
        lambda driver: driver.find_element(By.CSS_SELECTOR, "#training-step h2").text
        == expected_guess_line
    )
    browser.find_element(
        By.XPATH, "//*[@id='training-step']//button[normalize-space()='Non']"
    ).click()

    for _ in non_empty_lines[4:]:
        wait.until(
            EC.element_to_be_clickable(
                (
                    By.XPATH,
                    "//*[@id='training-step']//button[normalize-space()='Montrer la ligne']",
                )
            )
        ).click()
        wait.until(
            EC.element_to_be_clickable(
                (By.XPATH, "//*[@id='training-step']//button[normalize-space()='Oui']")
            )
        ).click()

    wait.until(
        EC.text_to_be_present_in_element(
            (By.CSS_SELECTOR, "#training-step h4"), "Résultat final"
        )
    )
    wait.until(
        lambda driver: len(
            json.loads(
                driver.find_element(By.ID, "training-step").get_attribute(
                    "data-training-stats"
                )
            )
        )
        == 1
    )
    saved_stats = json.loads(
        browser.find_element(By.ID, "training-step").get_attribute(
            "data-training-stats"
        )
    )
    assert saved_stats[0]["song_title"] == song_title
    assert len(saved_stats[0]["guessed_lines"]) == len(non_empty_lines) - 3
    assert list(saved_stats[0]["guessed_lines"].values()) == [
        False,
        *([True] * (len(non_empty_lines) - 4)),
    ]
    assert browser.execute_script("""
        return [...document.querySelectorAll("#training-step div")]
            .filter((node) => node.style.color === "red").length;
        """) == 1

    update_requests_after = browser.execute_script("""
        return performance.getEntriesByType("resource")
            .filter((entry) => entry.name.includes("/_dash-update-component"))
            .length;
        """)
    assert update_requests_after == update_requests_before
