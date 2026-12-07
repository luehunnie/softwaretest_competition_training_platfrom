"""v02 参考脚本。四题预期执行结果为通过、通过、失败、失败。"""

import argparse
import unittest
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


PRODUCT_FIELD = "请输入条码、名称、助记码、规格、型号等信息"


class ErpGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = webdriver.Chrome(service=Service(args.driver))
        cls.addClassCleanup(cls.driver.quit)
        cls.driver.set_window_size(1650, 950)
        cls.wait = WebDriverWait(cls.driver, 20)
        cls.driver.get(args.base)
        input("在弹出的 Chrome 用训练总管登录并进入首页，回到这里按回车。")
        cls.wait.until(EC.url_contains("/dashboard/analysis"))

    def search(self, page, placeholder, text, use_seed_dates=False):
        url = args.base.rstrip("/") + page
        changed_page = self.driver.current_url != url
        if changed_page:
            self.driver.get(url)
        field = self.wait.until(EC.element_to_be_clickable(
            (By.CSS_SELECTOR, f'input[placeholder="{placeholder}"]')
        ))
        if changed_page and use_seed_dates:
            input("在页面选择 2026-11-01 至 2026-11-30，回到这里按回车。")
        field.clear()
        field.send_keys(text)
        self.wait.until(EC.element_to_be_clickable(
            (By.CSS_SELECTOR, ".table-page-search-submitButtons button.ant-btn-primary")
        )).click()

    def row(self, key):
        return By.XPATH, f"//tbody/tr[td[normalize-space()='{key}']]"

    def cell(self, row, heading):
        headers = self.driver.find_elements(By.CSS_SELECTOR, ".ant-table-scroll thead th")
        index = [header.text.strip() for header in headers].index(heading)
        return row.find_elements(By.TAG_NAME, "td")[index].text

    def evidence(self, name):
        self.driver.save_screenshot(str(args.evidence / f"{name}.png"))

    def refund(self, bill, expected, evidence):
        self.search("/bill/purchase_back", "请输入单据编号", bill, use_seed_dates=True)
        row = self.wait.until(EC.visibility_of_element_located(self.row(bill)))
        actual = self.cell(row, "待退金额")
        self.evidence(evidence)
        self.assertEqual(actual, expected, bill)

    def test_01_refund_with_fee(self):
        self.refund("FX-RETURN-FEE", "105.00", "A7-01")

    def test_02_refund_without_fee(self):
        self.refund("FX-RETURN-ZERO", "100.00", "A7-02")

    def test_03_stock_threshold(self):
        self.search("/report/stock_warning_report", PRODUCT_FIELD, "FX-WARN-")
        low = self.wait.until(EC.visibility_of_element_located(self.row("FX-WARN-LOW")))
        self.evidence("A7-03")
        self.assertEqual(self.cell(low, "建议入库量"), "1")
        for code in ("FX-WARN-EQ", "FX-WARN-HIGH"):
            with self.subTest(code=code):
                self.assertEqual(len(self.driver.find_elements(*self.row(code))), 0, code)

    def test_04_stock_value(self):
        self.search("/report/in_out_stock_report", PRODUCT_FIELD, "FX-PRICE", use_seed_dates=True)
        self.wait.until(EC.visibility_of_element_located(self.row("FX-PRICE")))
        summary = self.wait.until(EC.visibility_of_element_located((
            By.XPATH,
            "//span[contains(normalize-space(), '本期总结存：3.00，') "
            "and contains(normalize-space(), '总结存金额：')]",
        ))).text
        self.evidence("A7-04")
        self.assertEqual(summary.split("总结存金额：")[-1].strip(), "23.40")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.10.1:13000")
    parser.add_argument("--driver", help="离线练习时填写 ChromeDriver 路径")
    parser.add_argument("--evidence", type=Path, default=Path("证据"))
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    unittest.main(argv=[__file__], verbosity=2)
