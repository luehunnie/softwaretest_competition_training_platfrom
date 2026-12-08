"""v10 工地工具结存的四道 A7 参考测试。"""

import argparse
import re
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


BUSINESS_DATE = date.fromisoformat("2026-03-31")
PRODUCT_FIELD = "请输入条码、名称、助记码、规格、型号等信息"


class ErpGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = webdriver.Chrome(service=Service(args.driver))
        cls.addClassCleanup(cls.driver.quit)
        cls.driver.set_window_size(1650, 950)
        cls.wait = WebDriverWait(cls.driver, 20)
        cls.driver.get(args.base)
        input("在 Chrome 用 trainingadmin 登录并进入首页，回到终端按回车。")
        cls.wait.until(EC.url_contains("/dashboard/analysis"))

    def click(self, css):
        self.wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, css))).click()

    def calendar_month(self, panel):
        year = self.wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, panel + " .ant-calendar-year-select")))
        month = self.driver.find_element(By.CSS_SELECTOR, panel + " .ant-calendar-month-select")
        shown_year, shown_month = (int(re.search(r"\d+", element.text)[0]) for element in (year, month))
        return shown_year * 12 + shown_month

    def set_business_date(self):
        self.click(".table-page-search-wrapper .ant-calendar-picker")
        left = ".ant-calendar-range-left"
        right = ".ant-calendar-range-right"
        target = BUSINESS_DATE.year * 12 + BUSINESS_DATE.month
        panel = left if target <= self.calendar_month(left) else right
        difference = target - self.calendar_month(panel)
        direction = "prev" if difference < 0 else "next"
        for _ in range(abs(difference)):
            self.click(f"{panel} .ant-calendar-{direction}-month-btn")
        day = f"{BUSINESS_DATE.year}年{BUSINESS_DATE.month}月{BUSINESS_DATE.day}日"
        for _ in range(2):
            panel = left if target == self.calendar_month(left) else right
            self.click(f'{panel} td[title="{day}"] .ant-calendar-date')
        self.wait.until(EC.invisibility_of_element_located((By.CSS_SELECTOR, ".ant-calendar-range")))

    def search(self, page, placeholder, text, use_seed_date=False):
        url = args.base.rstrip("/") + page
        if self.driver.current_url != url:
            self.driver.get(url)
            if use_seed_date:
                self.set_business_date()
        field = self.wait.until(EC.element_to_be_clickable(
            (By.CSS_SELECTOR, f'input[placeholder="{placeholder}"]')
        ))
        field.clear()
        field.send_keys(text)
        self.click(".table-page-search-submitButtons button.ant-btn-primary")
        self.wait.until(EC.invisibility_of_element_located((By.CSS_SELECTOR, ".ant-spin-spinning")))

    def row(self, key):
        return By.XPATH, f"//div[contains(@class, 'ant-table-body')]//tbody/tr[td[normalize-space()='{key}']]"

    def cell(self, row, heading):
        headers = self.driver.find_elements(By.CSS_SELECTOR, ".ant-table-scroll thead th")
        index = [header.text.strip() for header in headers].index(heading)
        return row.find_elements(By.TAG_NAME, "td")[index].text.strip()

    def evidence(self, name):
        self.driver.save_screenshot(str(args.evidence / f"{name}.png"))

    def refund(self, bill, fee, expected, evidence):
        self.search("/bill/purchase_back", "请输入单据编号", bill, use_seed_date=True)
        if not self.driver.find_elements(By.XPATH, "//th[normalize-space()='其它费用']"):
            settings = ".table-operator button:has(.anticon-setting)"
            self.click(settings)
            self.click('.ant-popover label:has(input[value="otherMoney"])')
            self.click(settings)
        row = self.wait.until(EC.presence_of_element_located(self.row(bill)))
        actual_fee = self.cell(row, "其它费用")
        actual = self.cell(row, "待退金额")
        self.evidence(evidence)
        self.assertEqual(Decimal(actual_fee or "0"), Decimal(fee), bill)
        self.assertEqual(actual, expected, bill)

    def test_01_refund_with_fee(self):
        self.refund("V10-RETURN-FEE", "17.15", "308.40", "A7-01")

    def test_02_refund_without_fee(self):
        self.refund("V10-RETURN-ZERO", "0.00", "291.25", "A7-02")

    def test_03_stock_threshold(self):
        for code, suggested in (("V10-WARN-LOW", 10), ("V10-WARN-EQ", None), ("V10-WARN-HIGH", None)):
            with self.subTest(code=code):
                self.search("/report/stock_warning_report", PRODUCT_FIELD, code)
                self.evidence(f"A7-03-{code}")
                rows = self.driver.find_elements(*self.row(code))
                self.assertEqual(len(rows), int(suggested is not None), code)
                if suggested is not None:
                    self.assertEqual(Decimal(self.cell(rows[0], "建议入库量")), suggested, code)

    def test_04_stock_value(self):
        self.search("/report/in_out_stock_report", PRODUCT_FIELD, "V10-PRICE", use_seed_date=True)
        row = self.wait.until(EC.presence_of_element_located(self.row("V10-PRICE")))
        summary = self.wait.until(EC.visibility_of_element_located((
            By.XPATH, "//span[contains(normalize-space(), '本期总结存：') and contains(normalize-space(), '总结存金额：')]",
        ))).text
        self.evidence("A7-04")
        self.assertEqual(Decimal(self.cell(row, "本期结存数量")), 12)
        self.assertEqual(Decimal(self.cell(row, "结存金额")), Decimal("189.72"))
        self.assertEqual(summary, "本期总结存：12.00，总结存金额：189.72")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.10.1:13000")
    parser.add_argument("--driver", help="离线练习时填写 ChromeDriver 路径")
    parser.add_argument("--evidence", type=Path, default=Path("证据"))
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    unittest.main(argv=[__file__], verbosity=2)
