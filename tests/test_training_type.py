from urllib.parse import quote, urljoin

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


def test_type_training_runs_in_browser(browser, live_server):
    song_title = "2 be 3"
    browser.get(urljoin(live_server, f"/training/type/{quote(song_title, safe='')}"))

    wait = WebDriverWait(browser, 20)
    data = wait.until(lambda driver: driver.find_element(By.ID, "training-type-data"))
    wait.until(lambda _: bool(data.get_attribute("data-lyrics")))
    update_requests_before = browser.execute_script("""
        return performance.getEntriesByType("resource")
            .filter((entry) => entry.name.includes("/_dash-update-component"))
            .length;
        """)

    lyrics_input = browser.find_element(By.ID, "user-lyrics")
    lyrics_input.send_keys("2 be 3 2 be 3")
    wait.until(
        EC.text_to_be_present_in_element(
            (By.ID, "verified-lyrics"), "Tous les mots tapés sont valides"
        )
    )
    lyrics_input.send_keys(" faux")
    wait.until(
        EC.text_to_be_present_in_element(
            (By.ID, "verified-lyrics"), "paroles tapées incorrectes"
        )
    )
    wait.until(
        lambda driver: int(
            driver.find_element(
                By.CSS_SELECTOR, "#user-lyrics-progress .progress-bar"
            ).get_attribute("aria-valuenow")
        )
        > 0
    )

    collapse_button = browser.find_element(By.ID, "collapse-button")
    browser.execute_script("arguments[0].click();", collapse_button)
    wait.until(
        lambda driver: "show"
        in driver.find_element(By.ID, "collapse").get_attribute("class").split()
    )

    update_requests_after = browser.execute_script("""
        return performance.getEntriesByType("resource")
            .filter((entry) => entry.name.includes("/_dash-update-component"))
            .length;
        """)
    assert update_requests_after == update_requests_before
