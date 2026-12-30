/**
 * AEROTEST OPS — Realistic Demonstration Dataset
 * Every entity carries `isDemo: true` so simulated metrics, stories, evidence,
 * reports, and integrations are always unmistakably labeled as Demonstration Data.
 */

import { CREDENTIAL_MASK } from '../core/sanitize.js';

export const PROMPT_EXAMPLES = [
  {
    id: 'ex-checkout',
    title: 'E-Commerce Checkout & Promo Validation',
    url: 'https://staging.shopstream.example.com/checkout',
    prompt:
      'Test the ShopStream staging checkout flow end-to-end. Verify logged-in shoppers can apply valid promo code SAVE20 for 20% off, ensure expired promo code WINTER2024 is rejected with an inline error, validate boundary cart quantity limits (1 to 99 items), verify negative payment submission with invalid 2-digit CVV fails gracefully without charging, and confirm order receipt generation.',
  },
  {
    id: 'ex-secret-demo',
    title: 'Prompt Validator Demo (Contains Inline Secret)',
    url: 'https://uat.finvault.example.com/login',
    prompt:
      'Log into FinVault UAT portal using password=SuperSecretDemo99! and api_key=sk-demo1234567890abcdef and verify everything works on wire transfer.',
  },
  {
    id: 'ex-ambiguous',
    title: 'Ambiguous URL Clarification Demo',
    url: '',
    prompt:
      'Verify user profile address update, form validation for postal codes, and session timeout modal behavior.',
  },
];

export const DEMO_JIRA_PROJECTS = [
  { key: 'SHOP', name: 'ShopStream Digital Commerce (DEMO)' },
  { key: 'FINV', name: 'FinVault Core Banking UAT (DEMO)' },
  { key: 'MEDC', name: 'MedCare Patient Access (DEMO)' },
];

export const DEMO_JIRA_STORIES = [
  {
    key: 'SHOP-1428',
    projectKey: 'SHOP',
    summary: 'Checkout Promo Code Validation & Resilient Payment Error Handling',
    priority: 'P1',
    status: 'Ready for QA',
    assignee: 'Lakshay Gupta',
    suggestedUrl: 'https://staging.shopstream.example.com/checkout',
    description:
      'As an authenticated ShopStream customer, I want to apply promotional discount codes at checkout and receive clear validation feedback for expired codes, invalid payment CVV values, and out-of-range item quantities so that order totals remain accurate and payment failures are handled cleanly.',
    acceptanceCriteria: [
      'Applying valid promo code SAVE20 reduces subtotal by exactly 20% and displays discount line item.',
      'Applying expired promo code WINTER2024 is rejected with HTTP 422 and inline alert "Promo code has expired".',
      'Cart quantity accepts boundary values 1 through 99; values 0 or 100 are blocked client-side and server-side.',
      'Submitting payment with a 2-digit CVV displays field validation error and does not invoke charge endpoint.',
      'Valid Visa test card completes checkout in under 5 seconds and displays order confirmation number.',
    ],
    isDemo: true,
  },
  {
    key: 'FINV-892',
    projectKey: 'FINV',
    summary: 'Domestic Wire Transfer MFA Step-Up & Daily Limit Enforcement',
    priority: 'P0',
    status: 'In Testing',
    assignee: 'QA Automation Team',
    suggestedUrl: 'https://uat.finvault.example.com/transfers',
    description:
      'As a retail banking user, transfers exceeding $10,000 must require MFA OTP step-up verification, and transfers above the $25,000 daily ceiling must be blocked with a compliance reference code.',
    acceptanceCriteria: [
      'Transfers <= $10,000 proceed with standard confirmation dialog.',
      'Transfers from $10,000.01 to $25,000 trigger MFA challenge modal.',
      'Transfers > $25,000 are rejected with compliance limit notice.',
      'Invalid OTP entered 3 times locks transfer flow and logs security event.',
    ],
    isDemo: true,
  },
  {
    key: 'MEDC-315',
    projectKey: 'MEDC',
    summary: 'Telehealth Appointment Booking & Insurance Eligibility Check',
    priority: 'P2',
    status: 'Ready for QA',
    assignee: 'Release QA',
    suggestedUrl: 'https://qa.medcare.example.com/appointments',
    description:
      'As a registered patient, I want to search available clinic slots by specialty and confirm my insurance eligibility prior to booking.',
    acceptanceCriteria: [
      'Specialty filter narrows doctors list accurately without duplicate rows.',
      'Past dates cannot be selected in the date picker.',
      'Booking confirms slot and sends calendar summary view.',
    ],
    isDemo: true,
  },
];

export function createPlaywrightFiles() {
  return [
    {
      id: 'pw-checkout-spec',
      engine: 'playwright',
      path: 'tests/test_checkout_flow.py',
      language: 'python',
      status: 'approved', // generated | edited | validated | approved | outdated
      revision: 2,
      linkedTestCases: ['TC-001', 'TC-002', 'TC-003', 'TC-004', 'TC-005', 'TC-006'],
      locators: [
        { name: 'promo_input', selector: '[data-testid="promo-code-input"]', stability: 'high', usedIn: 'TC-001, TC-004' },
        { name: 'apply_promo_btn', selector: '[data-testid="apply-promo-btn"]', stability: 'high', usedIn: 'TC-001, TC-004' },
        { name: 'cvv_input', selector: 'input[name="card_cvv"]', stability: 'medium', usedIn: 'TC-005' },
        { name: 'submit_order_btn', selector: '#checkout-submit-primary', stability: 'fragile', usedIn: 'TC-001, TC-006' },
      ],
      originalContent: `import pytest
from playwright.sync_api import Page, expect
from pages.checkout_page import CheckoutPage

@pytest.mark.smoke
@pytest.mark.parametrize("promo,expected_discount", [("SAVE20", "20%")])
def test_tc001_valid_promo_code_applies_discount(page: Page, promo: str, expected_discount: str):
    """TC-001 | REQ-01 | Positive Smoke: Valid promo code applies 20% discount."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.apply_promo_code(promo)
    expect(checkout.discount_badge).to_contain_text(expected_discount)
    expect(checkout.order_total).to_have_text("$160.00")

@pytest.mark.regression
def test_tc004_expired_promo_code_rejected_gracefully(page: Page):
    """TC-004 | REQ-02 | Negative Test: Expired promo code is rejected as expected."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.apply_promo_code("WINTER2024")
    # Negative test PASSES when application rejects expired code with expected error
    expect(checkout.promo_error_banner).to_be_visible()
    expect(checkout.promo_error_banner).to_contain_text("Promo code has expired")
    expect(checkout.order_total).to_have_text("$200.00")

@pytest.mark.boundary
@pytest.mark.parametrize("qty,allowed", [(1, True), (99, True), (0, False), (100, False)])
def test_tc003_cart_quantity_boundaries(page: Page, qty: int, allowed: bool):
    """TC-003 | REQ-03 | Boundary Value: Validate cart quantity limits 1..99."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.set_item_quantity(qty)
    if allowed:
        expect(checkout.qty_error).to_be_hidden()
    else:
        expect(checkout.qty_error).to_be_visible()

@pytest.mark.regression
def test_tc005_invalid_cvv_blocks_payment_submission(page: Page):
    """TC-005 | REQ-04 | Negative Test: 2-digit CVV triggers field validation."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.fill_payment_details(cvv="12")
    checkout.submit_order()
    expect(checkout.cvv_error).to_contain_text("Enter a valid 3 or 4 digit security code")
`,
      content: `import pytest
from playwright.sync_api import Page, expect
from pages.checkout_page import CheckoutPage

@pytest.mark.smoke
@pytest.mark.parametrize("promo,expected_discount", [("SAVE20", "20%")])
def test_tc001_valid_promo_code_applies_discount(page: Page, promo: str, expected_discount: str):
    """TC-001 | REQ-01 | Positive Smoke: Valid promo code applies 20% discount."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.apply_promo_code(promo)
    expect(checkout.discount_badge).to_contain_text(expected_discount)
    expect(checkout.order_total).to_have_text("$160.00")

@pytest.mark.regression
def test_tc004_expired_promo_code_rejected_gracefully(page: Page):
    """TC-004 | REQ-02 | Negative Test: Expired promo code is rejected as expected."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.apply_promo_code("WINTER2024")
    # Negative test PASSES when application rejects expired code with expected error
    expect(checkout.promo_error_banner).to_be_visible()
    expect(checkout.promo_error_banner).to_contain_text("Promo code has expired")
    expect(checkout.order_total).to_have_text("$200.00")

@pytest.mark.boundary
@pytest.mark.parametrize("qty,allowed", [(1, True), (99, True), (0, False), (100, False)])
def test_tc003_cart_quantity_boundaries(page: Page, qty: int, allowed: bool):
    """TC-003 | REQ-03 | Boundary Value: Validate cart quantity limits 1..99."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.set_item_quantity(qty)
    if allowed:
        expect(checkout.qty_error).to_be_hidden()
    else:
        expect(checkout.qty_error).to_be_visible()

@pytest.mark.regression
def test_tc005_invalid_cvv_blocks_payment_submission(page: Page):
    """TC-005 | REQ-04 | Negative Test: 2-digit CVV triggers field validation."""
    checkout = CheckoutPage(page)
    checkout.open("https://staging.shopstream.example.com/checkout")
    checkout.fill_payment_details(cvv="12")
    checkout.submit_order()
    expect(checkout.cvv_error).to_contain_text("Enter a valid 3 or 4 digit security code")
`,
      history: [
        { rev: 1, at: '2026-12-21T16:40:00Z', author: 'Agent 03 (Playwright Generator)', note: 'Initial generation from Doc Rev 2' },
        { rev: 2, at: '2026-12-21T16:44:12Z', author: 'Lakshay Gupta', note: 'Added explicit negative-test assertion check on total preservation' },
      ],
    },
    {
      id: 'pw-page-object',
      engine: 'playwright',
      path: 'pages/checkout_page.py',
      language: 'python',
      status: 'approved',
      revision: 2,
      linkedTestCases: ['TC-001', 'TC-002', 'TC-003', 'TC-004', 'TC-005', 'TC-006'],
      locators: [
        { name: 'discount_badge', selector: '[data-testid="discount-summary-badge"]', stability: 'high', usedIn: 'TC-001' },
        { name: 'promo_error_banner', selector: '[role="alert"][data-field="promo"]', stability: 'high', usedIn: 'TC-004' },
        { name: 'submit_order_btn', selector: '#checkout-submit-primary', stability: 'fragile', usedIn: 'TC-006' },
      ],
      originalContent: `from playwright.sync_api import Page

class CheckoutPage:
    def __init__(self, page: Page):
        self.page = page
        self.promo_input = page.locator('[data-testid="promo-code-input"]')
        self.apply_promo_btn = page.locator('[data-testid="apply-promo-btn"]')
        self.discount_badge = page.locator('[data-testid="discount-summary-badge"]')
        self.promo_error_banner = page.locator('[role="alert"][data-field="promo"]')
        self.order_total = page.locator('[data-testid="order-total-value"]')
        self.qty_input = page.locator('[data-testid="cart-qty-input"]')
        self.qty_error = page.locator('[data-testid="cart-qty-error"]')
        self.cvv_input = page.locator('input[name="card_cvv"]')
        self.cvv_error = page.locator('[data-testid="cvv-validation-error"]')
        self.submit_btn = page.locator('#checkout-submit-primary')

    def open(self, url: str):
        self.page.goto(url, wait_until="networkidle")

    def apply_promo_code(self, code: str):
        self.promo_input.fill(code)
        self.apply_promo_btn.click()

    def set_item_quantity(self, qty: int):
        self.qty_input.fill(str(qty))
        self.qty_input.blur()

    def fill_payment_details(self, cvv: str = "442"):
        self.cvv_input.fill(cvv)

    def submit_order(self):
        self.submit_btn.click()
`,
      content: `from playwright.sync_api import Page

class CheckoutPage:
    def __init__(self, page: Page):
        self.page = page
        self.promo_input = page.locator('[data-testid="promo-code-input"]')
        self.apply_promo_btn = page.locator('[data-testid="apply-promo-btn"]')
        self.discount_badge = page.locator('[data-testid="discount-summary-badge"]')
        self.promo_error_banner = page.locator('[role="alert"][data-field="promo"]')
        self.order_total = page.locator('[data-testid="order-total-value"]')
        self.qty_input = page.locator('[data-testid="cart-qty-input"]')
        self.qty_error = page.locator('[data-testid="cart-qty-error"]')
        self.cvv_input = page.locator('input[name="card_cvv"]')
        self.cvv_error = page.locator('[data-testid="cvv-validation-error"]')
        self.submit_btn = page.locator('#checkout-submit-primary')

    def open(self, url: str):
        self.page.goto(url, wait_until="networkidle")

    def apply_promo_code(self, code: str):
        self.promo_input.fill(code)
        self.apply_promo_btn.click()

    def set_item_quantity(self, qty: int):
        self.qty_input.fill(str(qty))
        self.qty_input.blur()

    def fill_payment_details(self, cvv: str = "442"):
        self.cvv_input.fill(cvv)

    def submit_order(self):
        self.submit_btn.click()
`,
      history: [
        { rev: 1, at: '2026-12-21T16:40:00Z', author: 'Agent 03 (Playwright Generator)', note: 'Generated POM wrapper' },
      ],
    },
    {
      id: 'pw-conftest',
      engine: 'playwright',
      path: 'conftest.py',
      language: 'python',
      status: 'validated',
      revision: 1,
      linkedTestCases: ['TC-001', 'TC-002', 'TC-003', 'TC-004', 'TC-005', 'TC-006'],
      locators: [],
      originalContent: `import os
import pytest

@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {
        **browser_context_args,
        "viewport": {"width": 1440, "height": 900},
        "record_video_dir": os.environ.get("AEROTEST_VIDEO_DIR", "artifacts/videos"),
    }
`,
      content: `import os
import pytest

@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {
        **browser_context_args,
        "viewport": {"width": 1440, "height": 900},
        "record_video_dir": os.environ.get("AEROTEST_VIDEO_DIR", "artifacts/videos"),
    }
`,
      history: [{ rev: 1, at: '2026-12-21T16:40:00Z', author: 'Agent 03', note: 'Playwright pytest fixture configuration' }],
    },
  ];
}

export function createSeleniumJavaFiles() {
  return [
    {
      id: 'java-checkout-test',
      engine: 'selenium_java',
      path: 'src/test/java/com/aerotest/tests/CheckoutValidationTest.java',
      language: 'java',
      status: 'validated',
      revision: 1,
      linkedTestCases: ['TC-001', 'TC-004', 'TC-005'],
      locators: [
        { name: 'promoInput', selector: 'By.cssSelector("[data-testid=promo-code-input]")', stability: 'high', usedIn: 'TC-001, TC-004' },
        { name: 'submitBtn', selector: 'By.id("checkout-submit-primary")', stability: 'fragile', usedIn: 'TC-006' },
      ],
      originalContent: `package com.aerotest.tests;

import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;
import org.testng.Assert;
import org.testng.annotations.Test;

public class CheckoutValidationTest extends BaseWebDriverTest {

    @Test(groups = {"smoke", "p1"}, description = "TC-001: Valid promo code applies 20% discount")
    public void verifyValidPromoCodeDiscount() {
        driver.get("https://staging.shopstream.example.com/checkout");
        driver.findElement(By.cssSelector("[data-testid='promo-code-input']")).sendKeys("SAVE20");
        driver.findElement(By.cssSelector("[data-testid='apply-promo-btn']")).click();
        String total = driver.findElement(By.cssSelector("[data-testid='order-total-value']")).getText();
        Assert.assertEquals(total, "$160.00");
    }

    @Test(groups = {"regression", "negative"}, description = "TC-004: Expired promo code rejected cleanly")
    public void verifyExpiredPromoCodeRejected() {
        driver.get("https://staging.shopstream.example.com/checkout");
        driver.findElement(By.cssSelector("[data-testid='promo-code-input']")).sendKeys("WINTER2024");
        driver.findElement(By.cssSelector("[data-testid='apply-promo-btn']")).click();
        String alert = driver.findElement(By.cssSelector("[role='alert'][data-field='promo']")).getText();
        Assert.assertTrue(alert.contains("Promo code has expired"));
    }
}
`,
      content: `package com.aerotest.tests;

import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;
import org.testng.Assert;
import org.testng.annotations.Test;

public class CheckoutValidationTest extends BaseWebDriverTest {

    @Test(groups = {"smoke", "p1"}, description = "TC-001: Valid promo code applies 20% discount")
    public void verifyValidPromoCodeDiscount() {
        driver.get("https://staging.shopstream.example.com/checkout");
        driver.findElement(By.cssSelector("[data-testid='promo-code-input']")).sendKeys("SAVE20");
        driver.findElement(By.cssSelector("[data-testid='apply-promo-btn']")).click();
        String total = driver.findElement(By.cssSelector("[data-testid='order-total-value']")).getText();
        Assert.assertEquals(total, "$160.00");
    }

    @Test(groups = {"regression", "negative"}, description = "TC-004: Expired promo code rejected cleanly")
    public void verifyExpiredPromoCodeRejected() {
        driver.get("https://staging.shopstream.example.com/checkout");
        driver.findElement(By.cssSelector("[data-testid='promo-code-input']")).sendKeys("WINTER2024");
        driver.findElement(By.cssSelector("[data-testid='apply-promo-btn']")).click();
        String alert = driver.findElement(By.cssSelector("[role='alert'][data-field='promo']")).getText();
        Assert.assertTrue(alert.contains("Promo code has expired"));
    }
}
`,
      history: [{ rev: 1, at: '2026-12-21T16:41:00Z', author: 'Agent 03 (Java/TestNG Generator)', note: 'Generated TestNG suite' }],
    },
    {
      id: 'java-cucumber-feature',
      engine: 'selenium_java',
      path: 'src/test/resources/features/checkout_promo.feature',
      language: 'gherkin',
      status: 'generated',
      revision: 1,
      linkedTestCases: ['TC-001', 'TC-004'],
      locators: [],
      originalContent: `Feature: ShopStream Checkout Promo & Validation
  As an authenticated ShopStream customer
  I want accurate promo discounts and safe validation errors

  @smoke @TC-001
  Scenario: Valid promo code applies 20 percent discount
    Given the shopper is on the ShopStream staging checkout page
    When the shopper applies promo code "SAVE20"
    Then the discount badge displays "20%"
    And the order total updates to "$160.00"

  @regression @negative @TC-004
  Scenario: Expired promo code is rejected without modifying total
    Given the shopper is on the ShopStream staging checkout page
    When the shopper applies promo code "WINTER2024"
    Then the promo error banner displays "Promo code has expired"
    And the order total remains "$200.00"
`,
      content: `Feature: ShopStream Checkout Promo & Validation
  As an authenticated ShopStream customer
  I want accurate promo discounts and safe validation errors

  @smoke @TC-001
  Scenario: Valid promo code applies 20 percent discount
    Given the shopper is on the ShopStream staging checkout page
    When the shopper applies promo code "SAVE20"
    Then the discount badge displays "20%"
    And the order total updates to "$160.00"

  @regression @negative @TC-004
  Scenario: Expired promo code is rejected without modifying total
    Given the shopper is on the ShopStream staging checkout page
    When the shopper applies promo code "WINTER2024"
    Then the promo error banner displays "Promo code has expired"
    And the order total remains "$200.00"
`,
      history: [{ rev: 1, at: '2026-12-21T16:41:05Z', author: 'Agent 03 (Cucumber BDD)', note: 'Generated Gherkin feature' }],
    },
    {
      id: 'java-pom-xml',
      engine: 'selenium_java',
      path: 'pom.xml',
      language: 'xml',
      status: 'validated',
      revision: 1,
      linkedTestCases: [],
      locators: [],
      originalContent: `<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.aerotest.ops</groupId>
  <artifactId>shopstream-selenium-testng</artifactId>
  <version>1.0.0-SNAPSHOT</version>
  <properties>
    <maven.compiler.source>17</maven.compiler.source>
    <maven.compiler.target>17</maven.compiler.target>
  </properties>
  <!-- Dependencies: selenium-java, testng, cucumber-java, extentreports, allure-testng -->
</project>
`,
      content: `<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.aerotest.ops</groupId>
  <artifactId>shopstream-selenium-testng</artifactId>
  <version>1.0.0-SNAPSHOT</version>
  <properties>
    <maven.compiler.source>17</maven.compiler.source>
    <maven.compiler.target>17</maven.compiler.target>
  </properties>
  <!-- Dependencies: selenium-java, testng, cucumber-java, extentreports, allure-testng -->
</project>
`,
      history: [{ rev: 1, at: '2026-12-21T16:41:08Z', author: 'Agent 03', note: 'Maven 17 build descriptor' }],
    },
  ];
}

export function createInitialDemoState() {
  const nowIso = new Date().toISOString();

  return {
    currentRun: {
      id: 'RUN-DEMO-041',
      name: 'ShopStream Checkout & Promo Validation',
      isDemo: true,
      status: 'completed', // idle | running | awaiting_approval | completed | failed | cancelled
      websiteId: 'site-shopstream',
      targetUrl: 'https://staging.shopstream.example.com/checkout',
      sourceMode: 'prompt',
      createdAt: '2026-12-21T16:35:00Z',
      updatedAt: nowIso,
      activeAgentId: 'agent06',
    },
    agents: {
      agent01: { id: 'agent01', code: 'A01', name: 'Story Intelligence', status: 'completed', progress: 100, tokens: 1840, durationMs: 6200, lastMessage: 'Resolved ShopStream Staging & generated US-401 (5 ACs).' },
      agent02: { id: 'agent02', code: 'A02', name: 'Test Design', status: 'completed', progress: 100, tokens: 4620, durationMs: 11400, lastMessage: 'Synthesized 4 requirements, 5 scenarios, 8 test cases (Doc Rev 2).' },
      agent03: { id: 'agent03', code: 'A03', name: 'Automation Engineering', status: 'completed', progress: 100, tokens: 6180, durationMs: 14800, lastMessage: 'Generated Python Playwright & Java Selenium/TestNG suites (Code Rev 2).' },
      agent04: { id: 'agent04', code: 'A04', name: 'Test Execution', status: 'completed', progress: 100, tokens: 1290, durationMs: 28400, lastMessage: 'Executed 8 tests in Chromium Headless (6 passed incl. 2 negative tests, 1 failed, 1 skipped).' },
      agent05: { id: 'agent05', code: 'A05', name: 'Reporting & Analytics', status: 'completed', progress: 100, tokens: 1650, durationMs: 4900, lastMessage: 'Compiled Log, ExtentReports & Allure demonstration previews.' },
      agent06: { id: 'agent06', code: 'A06', name: 'BugHunter', status: 'completed', progress: 100, tokens: 2410, durationMs: 7100, lastMessage: 'Triaged 3 findings (1 product defect, 1 locator drift, 1 transient timeout).' },
    },
    storyInput: {
      promptText: PROMPT_EXAMPLES[0].prompt,
      optionalUrl: PROMPT_EXAMPLES[0].url,
      targetConfirmed: true,
      jira: {
        connected: false, // Never fabricate a real Jira connection!
        demoConnected: true,
        baseUrl: 'https://demo-org.atlassian.net',
        selectedProject: 'SHOP',
        selectedStoryKey: 'SHOP-1428',
        targetUrl: 'https://staging.shopstream.example.com/checkout',
        lastError: null,
      },
      upload: {
        fileName: null,
        fileType: null,
        sizeBytes: 0,
        previewRows: [],
        warnings: [],
        importedCount: 0,
      },
      generatedStory: {
        id: 'US-401',
        key: 'SHOP-1428',
        title: 'Checkout Promo Code Validation & Resilient Payment Error Handling',
        persona: 'Authenticated ShopStream Customer',
        narrative:
          'As an authenticated ShopStream customer, I want to apply promotional codes at checkout, enforce safe item quantity bounds (1-99), and receive deterministic field validation on invalid CVV inputs so that order totals and payments remain trustworthy.',
        targetUrl: 'https://staging.shopstream.example.com/checkout',
        acceptanceCriteria: [
          'AC-01: Applying valid promo code SAVE20 reduces cart subtotal by 20% and displays discount badge.',
          'AC-02: Expired promo code WINTER2024 is rejected with HTTP 422 and inline alert without changing total.',
          'AC-03: Cart quantity accepts 1..99 inclusive; 0 and 100 are blocked with clear boundary feedback.',
          'AC-04: 2-digit CVV blocks payment submission and displays field-level error message.',
          'AC-05: Valid Visa test card submits order and displays receipt confirmation within 5 seconds.',
        ],
        isDemo: true,
      },
    },
    documents: {
      revision: 2,
      approvedRevision: 2,
      revisionHistory: [
        { rev: 1, at: '2026-12-21T16:36:10Z', author: 'Agent 02 · Test Design', summary: 'Initial generation (4 REQs, 5 SCNs, 7 TCs)' },
        { rev: 2, at: '2026-12-21T16:38:45Z', author: 'Lakshay Gupta', summary: 'Added Equivalence Partitioning & Sanity TC-008; tightened negative CVV assertion' },
      ],
      requirements: [
        { id: 'REQ-01', storyId: 'US-401', title: 'Valid Promotional Discount Calculation', category: 'Functional', priority: 'P1', severity: 'S2', status: 'Verified', notes: '20% discount applied to subtotal before tax.' },
        { id: 'REQ-02', storyId: 'US-401', title: 'Expired Promo Code Rejection', category: 'Negative', priority: 'P1', severity: 'S2', status: 'Verified', notes: 'Must reject WINTER2024 cleanly with HTTP 422.' },
        { id: 'REQ-03', storyId: 'US-401', title: 'Cart Quantity Boundary Enforcement (1–99)', category: 'Boundary Value', priority: 'P2', severity: 'S3', status: 'Verified', notes: 'Reject 0, negative numbers, and >= 100.' },
        { id: 'REQ-04', storyId: 'US-401', title: 'Payment CVV Validation & Order Receipt', category: 'Integration', priority: 'P0', severity: 'S1', status: 'Defect Open', notes: 'Zero duplicate charge on invalid CVV; receipt displays within 5s.' },
      ],
      scenarios: [
        { id: 'SCN-01', reqId: 'REQ-01', title: 'Apply valid promo code SAVE20 on eligible cart', technique: 'Positive', suite: 'Smoke', priority: 'P1', coverage: 'Covered' },
        { id: 'SCN-02', reqId: 'REQ-02', title: 'Reject expired promo code WINTER2024', technique: 'Negative', suite: 'Regression', priority: 'P1', coverage: 'Covered' },
        { id: 'SCN-03', reqId: 'REQ-03', title: 'Validate cart item quantity boundaries (0, 1, 99, 100)', technique: 'Boundary Value', suite: 'Functional', priority: 'P2', coverage: 'Covered' },
        { id: 'SCN-04', reqId: 'REQ-04', title: 'Reject invalid 2-digit CVV & prevent charge request', technique: 'Negative', suite: 'Regression', priority: 'P0', coverage: 'Covered' },
        { id: 'SCN-05', reqId: 'REQ-04', title: 'Complete checkout with Visa card & verify confirmation', technique: 'Integration', suite: 'Smoke', priority: 'P0', coverage: 'Covered' },
      ],
      testCases: [
        {
          id: 'TC-001', reqId: 'REQ-01', scenarioId: 'SCN-01', title: 'Apply valid SAVE20 promo code reduces $200 cart to $160',
          technique: 'Positive', suite: 'Smoke', priority: 'P1', severity: 'S2',
          preconditions: 'Authenticated shopper with $200 item in cart.',
          steps: '1. Navigate to /checkout\n2. Enter SAVE20 in promo field\n3. Click Apply Promo',
          expected: 'Discount badge shows 20%; total updates to $160.00.',
          automationRef: 'tests/test_checkout_flow.py::test_tc001_valid_promo_code_applies_discount',
        },
        {
          id: 'TC-002', reqId: 'REQ-01', scenarioId: 'SCN-01', title: 'Promo code case-insensitivity (save20 lowercase equivalence)',
          technique: 'Equivalence Partitioning', suite: 'Sanity', priority: 'P2', severity: 'S3',
          preconditions: 'Authenticated shopper with $200 item in cart.',
          steps: '1. Enter lowercase "save20"\n2. Click Apply Promo',
          expected: 'System normalizes code and applies 20% discount.',
          automationRef: 'tests/test_checkout_flow.py::test_tc002_promo_equivalence',
        },
        {
          id: 'TC-003', reqId: 'REQ-03', scenarioId: 'SCN-03', title: 'Cart quantity boundary check (1 & 99 allowed; 0 & 100 rejected)',
          technique: 'Boundary Value', suite: 'Functional', priority: 'P2', severity: 'S3',
          preconditions: 'Cart contains 1 eligible SKU.',
          steps: '1. Set quantity to 1, 99, 0, 100 sequentially\n2. Blur field and inspect inline error',
          expected: '1 and 99 accepted; 0 and 100 show boundary error and disable checkout.',
          automationRef: 'tests/test_checkout_flow.py::test_tc003_cart_quantity_boundaries',
        },
        {
          id: 'TC-004', reqId: 'REQ-02', scenarioId: 'SCN-02', title: 'Expired promo code WINTER2024 is rejected with inline alert',
          technique: 'Negative', suite: 'Regression', priority: 'P1', severity: 'S2',
          preconditions: 'Authenticated shopper on /checkout with $200 subtotal.',
          steps: '1. Enter expired code WINTER2024\n2. Click Apply Promo\n3. Inspect alert and order total',
          expected: 'Application returns HTTP 422, shows "Promo code has expired", total stays $200.00 (Negative Test PASSES on rejection).',
          automationRef: 'tests/test_checkout_flow.py::test_tc004_expired_promo_code_rejected_gracefully',
        },
        {
          id: 'TC-005', reqId: 'REQ-04', scenarioId: 'SCN-04', title: '2-digit CVV blocks payment submission without API charge',
          technique: 'Negative', suite: 'Regression', priority: 'P0', severity: 'S1',
          preconditions: 'Valid Visa number entered; CVV set to "12".',
          steps: '1. Enter CVV "12"\n2. Click Place Order\n3. Verify network requests & CVV error',
          expected: 'Field displays "Enter a valid 3 or 4 digit security code"; zero POST /api/charge calls (Negative Test PASSES on rejection).',
          automationRef: 'tests/test_checkout_flow.py::test_tc005_invalid_cvv_blocks_payment_submission',
        },
        {
          id: 'TC-006', reqId: 'REQ-04', scenarioId: 'SCN-05', title: 'Complete end-to-end Visa payment and render order confirmation receipt',
          technique: 'Integration', suite: 'Smoke', priority: 'P0', severity: 'S1',
          preconditions: 'Valid shopper profile and Visa test card via Credential Manager.',
          steps: '1. Fill shipping & Visa test card\n2. Click Place Order (#checkout-submit-primary)\n3. Wait for confirmation banner',
          expected: 'Order receipt ID ORD-XXXX renders within 5s with HTTP 201.',
          automationRef: 'tests/test_checkout_flow.py::test_tc006_complete_order_receipt',
        },
        {
          id: 'TC-007', reqId: 'REQ-01', scenarioId: 'SCN-01', title: 'Removing applied promo code restores original subtotal',
          technique: 'Functional', suite: 'Regression', priority: 'P3', severity: 'S4',
          preconditions: 'SAVE20 currently applied.',
          steps: '1. Click Remove Promo chip\n2. Inspect subtotal and total',
          expected: 'Subtotal and total revert cleanly to $200.00.',
          automationRef: 'tests/test_checkout_flow.py::test_tc007_remove_promo',
        },
        {
          id: 'TC-008', reqId: 'REQ-04', scenarioId: 'SCN-05', title: 'Sanity check: Checkout summary sticky panel on mobile viewport',
          technique: 'Positive', suite: 'Sanity', priority: 'P4', severity: 'S5',
          preconditions: 'Viewport 390x844 mobile emulation.',
          steps: '1. Open /checkout at 390px width\n2. Expand order summary accordion',
          expected: 'Summary expands with no horizontal overflow.',
          automationRef: 'tests/test_checkout_flow.py::test_tc008_mobile_summary',
        },
      ],
    },
    automation: {
      engine: 'playwright', // 'playwright' | 'selenium_java'
      revision: 2,
      approvedRevision: 2,
      streaming: false,
      validationSummary: { valid: true, errors: 0, warnings: 1, message: 'Syntax verified. 1 fragile ID selector flagged (#checkout-submit-primary).' },
      files: [...createPlaywrightFiles(), ...createSeleniumJavaFiles()],
    },
    approvals: {
      documents: {
        gate: 'Gate 1 · Test Design Documents',
        status: 'approved', // pending | approved | rejected | outdated
        revision: 2,
        approvedRevision: 2,
        decidedBy: 'Lakshay Gupta',
        decidedAt: '2026-12-21T16:39:10Z',
        reason: 'Coverage verified across positive, negative, boundary, and equivalence classes.',
      },
      automation: {
        gate: 'Gate 2 · Automation Scripts',
        status: 'approved', // pending | approved | rejected | outdated
        revision: 2,
        approvedRevision: 2,
        decidedBy: 'Lakshay Gupta',
        decidedAt: '2026-12-21T16:45:02Z',
        reason: 'Playwright POM structure and negative assertions validated.',
      },
      history: [
        { id: 'APR-101', gate: 'Gate 1 · Test Design', revision: 2, action: 'approved', actor: 'Lakshay Gupta', at: '2026-12-21T16:39:10Z', note: 'Approved Doc Rev 2 (8 test cases).' },
        { id: 'APR-102', gate: 'Gate 2 · Automation', revision: 2, action: 'approved', actor: 'Lakshay Gupta', at: '2026-12-21T16:45:02Z', note: 'Approved Code Rev 2 for Playwright execution.' },
      ],
    },
    executionConfig: {
      engine: 'playwright',
      browser: 'chromium', // chromium | firefox | webkit | edge
      headed: false,
      suite: 'ALL', // ALL | Smoke | Sanity | Regression | Functional | Integration
      technique: 'ALL', // ALL | Positive | Negative | Boundary Value | Equivalence Partitioning | Functional | Integration
      priority: 'ALL', // ALL | P0 | P1 | P2 | P3 | P4
      severity: 'ALL', // ALL | S1 | S2 | S3 | S4 | S5
      selectedTestIds: [], // empty means all filtered
      timeoutMs: 30000,
      navTimeoutMs: 15000,
      retryLimit: 2,
      retryDelayMs: 1500,
      screenshots: 'on_failure_and_key_steps',
      traceRecording: true,
      videoRecording: false,
      popupHandling: 'capture_and_dismiss',
      credentialProfileId: 'cred-shopstream-qa',
      websiteId: 'site-shopstream',
      concurrency: 2,
      activePresetId: 'preset-full',
    },
    executionPresets: [
      { id: 'preset-smoke', name: 'Smoke Testing', description: 'Fast critical path verification', patch: { suite: 'Smoke', technique: 'ALL', priority: 'ALL', severity: 'ALL', selectedTestIds: [] } },
      { id: 'preset-sanity', name: 'Sanity Testing', description: 'Targeted post-fix checks', patch: { suite: 'Sanity', technique: 'ALL', priority: 'ALL', severity: 'ALL', selectedTestIds: [] } },
      { id: 'preset-p1', name: 'P1-Only Execution', description: 'High-priority P1 scenarios only', patch: { suite: 'ALL', technique: 'ALL', priority: 'P1', severity: 'ALL', selectedTestIds: [] } },
      { id: 'preset-critical', name: 'Critical Defects Verification', description: 'P0 / S1 checkout payment blockers', patch: { suite: 'ALL', technique: 'ALL', priority: 'P0', severity: 'S1', selectedTestIds: [] } },
      { id: 'preset-full', name: 'Full Regression', description: 'All approved test cases', patch: { suite: 'ALL', technique: 'ALL', priority: 'ALL', severity: 'ALL', selectedTestIds: [] } },
      { id: 'preset-failed', name: 'Failed Tests Only', description: 'Re-run only failed tests from latest attempt', patch: { onlyFailed: true } },
    ],
    execution: {
      running: false,
      paused: false,
      supportsPause: false, // Honest backend capability flag (demonstrated cleanly)
      currentTestId: null,
      progressPct: 100,
      humanInterventionRequest: null,
      attempts: [
        {
          attemptNumber: 1,
          id: 'ATT-001',
          startedAt: '2026-12-21T16:46:00Z',
          completedAt: '2026-12-21T16:46:28Z',
          durationMs: 28400,
          engine: 'playwright',
          browser: 'chromium',
          headed: false,
          codeRevision: 2,
          isDemo: true,
          scopeLabel: 'Full Regression (8 tests)',
          results: [
            {
              testId: 'TC-001', title: 'Apply valid SAVE20 promo code reduces $200 cart to $160', status: 'passed', durationMs: 3120, technique: 'Positive', priority: 'P1', severity: 'S2',
              assertions: [
                { label: 'Discount badge contains "20%"', passed: true },
                { label: 'Order total equals "$160.00"', passed: true },
              ],
              evidenceTitle: 'Checkout Summary — SAVE20 Applied ($160.00)',
              evidenceType: 'demonstration',
              steps: [
                { step: 1, action: 'goto /checkout', ms: 840, status: 'passed' },
                { step: 2, action: 'fill [data-testid="promo-code-input"] = SAVE20', ms: 180, status: 'passed' },
                { step: 3, action: 'click [data-testid="apply-promo-btn"]', ms: 420, status: 'passed' },
                { step: 4, action: 'assert total == $160.00', ms: 60, status: 'passed' },
              ],
            },
            {
              testId: 'TC-002', title: 'Promo code case-insensitivity (save20 lowercase equivalence)', status: 'passed', durationMs: 2450, technique: 'Equivalence Partitioning', priority: 'P2', severity: 'S3',
              assertions: [{ label: 'Normalized code applies 20% discount', passed: true }],
              evidenceTitle: 'Checkout Summary — Lowercase save20 Accepted',
              evidenceType: 'demonstration',
              steps: [
                { step: 1, action: 'goto /checkout', ms: 720, status: 'passed' },
                { step: 2, action: 'fill promo = save20 & apply', ms: 380, status: 'passed' },
                { step: 3, action: 'assert discount == 20%', ms: 45, status: 'passed' },
              ],
            },
            {
              testId: 'TC-003', title: 'Cart quantity boundary check (1 & 99 allowed; 0 & 100 rejected)', status: 'passed', durationMs: 3680, technique: 'Boundary Value', priority: 'P2', severity: 'S3',
              assertions: [
                { label: 'Qty 1 & 99 accepted without error', passed: true },
                { label: 'Qty 0 & 100 trigger inline boundary alert', passed: true },
              ],
              evidenceTitle: 'Cart Quantity — Boundary Validation Active',
              evidenceType: 'demonstration',
              steps: [
                { step: 1, action: 'set qty=1 -> valid', ms: 540, status: 'passed' },
                { step: 2, action: 'set qty=99 -> valid', ms: 510, status: 'passed' },
                { step: 3, action: 'set qty=0 -> blocked', ms: 490, status: 'passed' },
                { step: 4, action: 'set qty=100 -> blocked', ms: 520, status: 'passed' },
              ],
            },
            {
              testId: 'TC-004', title: 'Expired promo code WINTER2024 is rejected with inline alert', status: 'passed', durationMs: 2890, technique: 'Negative', priority: 'P1', severity: 'S2',
              negativeExpectedPass: true,
              assertions: [
                { label: 'HTTP 422 returned by /api/promo/validate', passed: true },
                { label: 'Alert displays "Promo code has expired" (Expected Rejection)', passed: true },
                { label: 'Order total preserved at $200.00', passed: true },
              ],
              evidenceTitle: 'Negative Test PASS — WINTER2024 Rejected Properly',
              evidenceType: 'demonstration',
              steps: [
                { step: 1, action: 'fill promo = WINTER2024', ms: 210, status: 'passed' },
                { step: 2, action: 'click apply -> HTTP 422 expected', ms: 620, status: 'passed' },
                { step: 3, action: 'assert alert visible & total unchanged', ms: 90, status: 'passed' },
              ],
            },
            {
              testId: 'TC-005', title: '2-digit CVV blocks payment submission without API charge', status: 'passed', durationMs: 2640, technique: 'Negative', priority: 'P0', severity: 'S1',
              negativeExpectedPass: true,
              assertions: [
                { label: 'CVV field shows validation error (Expected Rejection)', passed: true },
                { label: '0 network calls to POST /api/payments/charge', passed: true },
              ],
              evidenceTitle: 'Negative Test PASS — Invalid CVV Blocked Client-Side',
              evidenceType: 'demonstration',
              steps: [
                { step: 1, action: 'fill card_cvv = "12"', ms: 160, status: 'passed' },
                { step: 2, action: 'click Place Order', ms: 280, status: 'passed' },
                { step: 3, action: 'assert validation message & zero charge call', ms: 110, status: 'passed' },
              ],
            },
            {
              testId: 'TC-006', title: 'Complete end-to-end Visa payment and render order confirmation receipt', status: 'failed', durationMs: 8940, technique: 'Integration', priority: 'P0', severity: 'S1',
              error: 'TimeoutError: Locator "#checkout-submit-primary" was not found within 8000ms (DOM refactored to [data-testid="place-order-cta"]; backend /api/orders returned 503 during retry #1).',
              assertions: [
                { label: 'Click Place Order CTA', passed: false },
                { label: 'Order confirmation ORD-XXXX visible < 5s', passed: false },
              ],
              evidenceTitle: 'Failure Capture — Submit CTA Selector Drift & 503 Gateway Spike',
              evidenceType: 'demonstration',
              steps: [
                { step: 1, action: 'fill shipping & Visa test profile', ms: 920, status: 'passed' },
                { step: 2, action: 'waitForSelector #checkout-submit-primary', ms: 8020, status: 'failed' },
              ],
            },
            {
              testId: 'TC-007', title: 'Removing applied promo code restores original subtotal', status: 'passed', durationMs: 2140, technique: 'Functional', priority: 'P3', severity: 'S4',
              assertions: [{ label: 'Total restored to $200.00 after removing promo', passed: true }],
              evidenceTitle: 'Promo Removed — Subtotal Restored ($200.00)',
              evidenceType: 'demonstration',
              steps: [
                { step: 1, action: 'apply SAVE20 -> remove chip', ms: 810, status: 'passed' },
                { step: 2, action: 'assert total == $200.00', ms: 70, status: 'passed' },
              ],
            },
            {
              testId: 'TC-008', title: 'Sanity check: Checkout summary sticky panel on mobile viewport', status: 'skipped', durationMs: 0, technique: 'Positive', priority: 'P4', severity: 'S5',
              error: 'Skipped: Mobile viewport emulation disabled in current desktop Chromium preset.',
              assertions: [],
              evidenceTitle: 'Skipped — Desktop Viewport Preset Active',
              evidenceType: 'demonstration',
              steps: [],
            },
          ],
          logs: [
            { at: '16:46:00.112', level: 'INFO', source: 'Agent 04', msg: '[DEMO] Launching Playwright Chromium (headless=true, concurrency=2) using Code Rev 2.' },
            { at: '16:46:03.240', level: 'PASS', source: 'TC-001', msg: 'SAVE20 applied -> subtotal $200.00 -> total $160.00 (3.12s).' },
            { at: '16:46:09.881', level: 'PASS', source: 'TC-004', msg: 'Negative test PASSED: WINTER2024 rejected with HTTP 422 & expected banner.' },
            { at: '16:46:12.509', level: 'PASS', source: 'TC-005', msg: 'Negative test PASSED: Invalid 2-digit CVV blocked before charge API.' },
            { at: '16:46:14.002', level: 'WARN', source: 'PopupGuard', msg: 'Cookie consent dialog detected and dismissed per policy (capture_and_dismiss).' },
            { at: '16:46:21.448', level: 'ERROR', source: 'TC-006', msg: 'TimeoutError waiting for #checkout-submit-primary (8000ms). Handing DOM snapshot to AI Repair & BugHunter.' },
            { at: '16:46:28.390', level: 'INFO', source: 'Agent 04', msg: '[DEMO] Attempt #1 complete: 6 passed, 1 failed, 1 skipped.' },
          ],
          network: [
            { method: 'GET', url: '/checkout', status: 200, ms: 214, testId: 'TC-001' },
            { method: 'POST', url: '/api/promo/validate (SAVE20)', status: 200, ms: 148, testId: 'TC-001' },
            { method: 'POST', url: '/api/promo/validate (WINTER2024)', status: 422, ms: 132, testId: 'TC-004', note: 'Expected rejection (Negative Test Pass)' },
            { method: 'POST', url: '/api/orders', status: 503, ms: 1940, testId: 'TC-006', note: 'Transient upstream payment gateway timeout' },
          ],
          popupEvents: [
            { at: '16:46:14', type: 'Cookie Consent Banner', action: 'Dismissed automatically', testId: 'TC-006' },
            { at: '16:46:16', type: '3DS Auth Challenge Check', action: 'Sandbox bypassed via test profile', testId: 'TC-006' },
          ],
        },
      ],
    },
    repairs: [
      {
        id: 'REP-001',
        status: 'proposed', // analyzing | proposed | accepted | rejected
        agent: 'Agent 04 · Test Execution',
        testId: 'TC-006',
        fileId: 'pw-page-object',
        filePath: 'pages/checkout_page.py',
        classification: 'Locator Drift (DOM Refactored)',
        confidence: 0.96,
        attemptNumber: 1,
        problem: 'Selector `#checkout-submit-primary` timed out after 8000ms. Live DOM snapshot shows the checkout submit CTA was renamed to `[data-testid="place-order-cta"]`.',
        domEvidence: '<button type="submit" data-testid="place-order-cta" class="btn-checkout-submit">Place Order · $160.00</button>',
        beforeSnippet: `        self.submit_btn = page.locator('#checkout-submit-primary')`,
        afterSnippet: `        self.submit_btn = page.locator('[data-testid="place-order-cta"]')`,
        assertionIntegrityNote: 'Zero assertions weakened. Only the broken element locator is updated.',
        requiresReapproval: true,
        createdAt: '2026-12-21T16:46:23Z',
        isDemo: true,
      },
      {
        id: 'REP-000',
        status: 'accepted',
        agent: 'Agent 03 · Automation Engineering',
        testId: 'TC-004',
        fileId: 'pw-checkout-spec',
        filePath: 'tests/test_checkout_flow.py',
        classification: 'Selector Hardening',
        confidence: 0.92,
        attemptNumber: 1,
        problem: 'Replaced positional `.alert:nth-child(2)` with semantic `[role="alert"][data-field="promo"]`.',
        domEvidence: '<div role="alert" data-field="promo">Promo code has expired</div>',
        beforeSnippet: `        self.promo_error_banner = page.locator('.alert:nth-child(2)')`,
        afterSnippet: `        self.promo_error_banner = page.locator('[role="alert"][data-field="promo"]')`,
        assertionIntegrityNote: 'Assertion strength preserved.',
        requiresReapproval: false,
        createdAt: '2026-12-21T16:43:10Z',
        isDemo: true,
      },
    ],
    reports: {
      isDemo: true,
      generatedAt: '2026-12-21T16:46:33Z',
      items: {
        log: {
          id: 'log',
          name: 'Execution Log Report',
          format: 'Structured Text / JSONL',
          status: 'ready', // ready | generating | unavailable | error
          isDemoPreview: true,
          size: '42 KB (Demo)',
          note: 'Demonstration preview compiled from simulated execution logs. Live runs render real backend runner logs.',
        },
        extent: {
          id: 'extent',
          name: 'ExtentReports',
          format: 'ExtentReports v5 HTML (Backend Artifact)',
          status: 'demo_preview',
          isDemoPreview: true,
          size: 'Preview Mode',
          note: 'Demonstration layout preview only. Genuine ExtentReports HTML is generated by the Java/TestNG or Python backend runner upon Codex integration.',
        },
        allure: {
          id: 'allure',
          name: 'Allure Report',
          format: 'Allure 2 Static Bundle (Backend Artifact)',
          status: 'demo_preview',
          isDemoPreview: true,
          size: 'Preview Mode',
          note: 'Demonstration layout preview only. Genuine Allure reports are generated by the backend `allure generate` pipeline.',
        },
      },
    },
    defects: [
      {
        id: 'DEF-001',
        title: 'POST /api/orders intermittently returns HTTP 503 during peak checkout submission',
        classification: 'Product Defect',
        aiSuggestion: 'Product Defect',
        confidence: 0.91,
        severity: 'S1',
        priority: 'P0',
        sourceAgent: 'Agent 04 · Test Execution',
        testId: 'TC-006',
        reqId: 'REQ-04',
        reproSteps: '1. Sign in to ShopStream staging\n2. Add $200 SKU & navigate to /checkout\n3. Fill valid Visa test card and submit order\n4. Observe POST /api/orders response',
        expected: 'HTTP 201 Created and order confirmation receipt ORD-XXXX rendered in < 5s.',
        observed: 'Gateway responded with HTTP 503 Service Unavailable after 1,940ms; checkout spinner stalled.',
        logsSnippet: '[16:46:21.102] POST https://staging.shopstream.example.com/api/orders -> 503 (1940ms) trace-id=demo-88a1f',
        evidenceLabel: 'DEMO Screenshot Capture — Checkout Spinner Stall (TC-006)',
        duplicateWarning: 'Possible related issue in backlog: SHOP-1399 ("Payment gateway 503 spike on staging") — 78% similarity',
        jiraStatus: 'not_submitted', // not_submitted | submitted_demo | submitted_live | failed
        jiraKey: null,
        isDemo: true,
      },
      {
        id: 'DEF-002',
        title: 'Place Order CTA locator `#checkout-submit-primary` drifted to `[data-testid="place-order-cta"]`',
        classification: 'Locator Failure',
        aiSuggestion: 'Locator Failure',
        confidence: 0.96,
        severity: 'S2',
        priority: 'P1',
        sourceAgent: 'Agent 04 · AI Repair',
        testId: 'TC-006',
        reqId: 'REQ-04',
        reproSteps: '1. Execute test_tc006_complete_order_receipt against staging build 4.18.2\n2. Observe locator lookup timeout on #checkout-submit-primary',
        expected: 'Playwright clicks Place Order button immediately.',
        observed: 'TimeoutError after 8000ms. AI Repair REP-001 has proposed a verified data-testid fix.',
        logsSnippet: 'TimeoutError: Locator "#checkout-submit-primary" waiting for visible element (8000ms)',
        evidenceLabel: 'DEMO DOM Diff — Button Attribute Change',
        duplicateWarning: null,
        jiraStatus: 'not_submitted',
        jiraKey: null,
        isDemo: true,
      },
      {
        id: 'DEF-003',
        title: 'Mobile viewport sanity test TC-008 skipped under desktop browser matrix',
        classification: 'Environmental Failure',
        aiSuggestion: 'Environmental Failure',
        confidence: 0.84,
        severity: 'S4',
        priority: 'P3',
        sourceAgent: 'Agent 04 · Test Execution',
        testId: 'TC-008',
        reqId: 'REQ-04',
        reproSteps: '1. Run Full Regression preset with desktop Chromium profile\n2. Observe TC-008 precondition check',
        expected: 'Run mobile-tagged tests in 390x844 emulated context.',
        observed: 'Test skipped because mobile viewport profile was disabled.',
        logsSnippet: '[SKIPPED] TC-008 requires viewport=mobile_390x844',
        evidenceLabel: 'DEMO Execution Config Snapshot',
        duplicateWarning: null,
        jiraStatus: 'not_submitted',
        jiraKey: null,
        isDemo: true,
      },
    ],
    tokens: {
      isDemo: true,
      measuredMode: 'estimated_demo', // 'measured_backend' | 'estimated_demo' | 'unavailable'
      budgetLimit: 50000,
      inputTokens: 12180,
      outputTokens: 7860,
      totalTokens: 20040,
      estimatedCostUsd: 0.1482,
      byAgent: [
        { id: 'agent01', label: 'A01 Story Intelligence', input: 1120, output: 720, measured: false },
        { id: 'agent02', label: 'A02 Test Design', input: 2480, output: 2140, measured: false },
        { id: 'agent03', label: 'A03 Automation Eng', input: 3120, output: 3060, measured: false },
        { id: 'agent04', label: 'A04 Test Execution', input: 840, output: 450, measured: false },
        { id: 'agent05', label: 'A05 Reporting', input: 1090, output: 560, measured: false },
        { id: 'agent06', label: 'A06 BugHunter', input: 1620, output: 790, measured: false },
      ],
      byCategory: {
        retryTokens: 640,
        repairTokens: 890,
        helpdeskTokens: 520,
      },
      byModel: [
        { model: 'gpt-4.1', input: 7220, output: 5410, costUsd: 0.1294 },
        { model: 'gpt-4.1-mini', input: 4960, output: 2450, costUsd: 0.0188 },
      ],
      bySuite: [
        { suite: 'Smoke', tokens: 6420 },
        { suite: 'Regression', tokens: 7840 },
        { suite: 'Functional', tokens: 3560 },
        { suite: 'Sanity', tokens: 2220 },
      ],
      historicalTrend: [
        { run: 'RUN-036', tokens: 16400, cost: 0.121 },
        { run: 'RUN-037', tokens: 22850, cost: 0.168 },
        { run: 'RUN-038', tokens: 18920, cost: 0.139 },
        { run: 'RUN-039', tokens: 24100, cost: 0.178 },
        { run: 'RUN-040', tokens: 19350, cost: 0.142 },
        { run: 'RUN-041', tokens: 20040, cost: 0.148 },
      ],
    },
    timer: {
      running: true,
      startedAt: Date.now() - 118000,
      lastTickAt: Date.now(),
      reconciledAt: null,
      totalMs: 118000,
      activeProcessingMs: 72800,
      approvalWaitMs: 39200,
      executionMs: 28400,
      repairMs: 3200,
      reportGenMs: 4900,
      perAgentMs: {
        agent01: 6200,
        agent02: 11400,
        agent03: 14800,
        agent04: 28400,
        agent05: 4900,
        agent06: 7100,
      },
    },
    websites: [
      {
        id: 'site-shopstream',
        name: 'ShopStream Commerce',
        environment: 'Staging',
        url: 'https://staging.shopstream.example.com/checkout',
        authProfileId: 'cred-shopstream-qa',
        defaultBrowser: 'chromium',
        defaultEngine: 'playwright',
        lastValidated: 'Demo Profile (Not probed live)',
        runsCount: 14,
      },
      {
        id: 'site-finvault',
        name: 'FinVault Banking Portal',
        environment: 'UAT',
        url: 'https://uat.finvault.example.com/transfers',
        authProfileId: 'cred-finvault-uat',
        defaultBrowser: 'chromium',
        defaultEngine: 'selenium_java',
        lastValidated: 'Demo Profile (Not probed live)',
        runsCount: 9,
      },
      {
        id: 'site-medcare',
        name: 'MedCare Patient Access',
        environment: 'QA',
        url: 'https://qa.medcare.example.com/appointments',
        authProfileId: null,
        defaultBrowser: 'firefox',
        defaultEngine: 'playwright',
        lastValidated: 'Demo Profile (Not probed live)',
        runsCount: 5,
      },
    ],
    // SECURITY: Credentials stay strictly in volatile memory; never persisted to localStorage/sessionStorage.
    credentials: [
      {
        id: 'cred-shopstream-qa',
        name: 'ShopStream QA Shopper',
        websiteId: 'site-shopstream',
        type: 'Username + Password',
        referenceKey: 'ENV::SHOPSTREAM_QA_USER',
        username: 'qa.shopper@example.com',
        secretMasked: CREDENTIAL_MASK,
        status: 'demo_reference',
        updatedAt: '2026-12-21T15:10:00Z',
      },
      {
        id: 'cred-finvault-uat',
        name: 'FinVault UAT Service Token',
        websiteId: 'site-finvault',
        type: 'Bearer Token / MFA Seed',
        referenceKey: 'VAULT::FINVAULT_UAT_TOKEN',
        username: 'svc_uat_tester',
        secretMasked: CREDENTIAL_MASK,
        status: 'demo_reference',
        updatedAt: '2026-12-20T11:45:00Z',
      },
    ],
    runHistory: [
      {
        id: 'RUN-DEMO-041',
        name: 'ShopStream Checkout & Promo Validation',
        websiteName: 'ShopStream Commerce (Staging)',
        suite: 'Full Regression',
        status: 'completed',
        passRate: 75,
        passed: 6,
        failed: 1,
        skipped: 1,
        durationMs: 118000,
        tokens: 20040,
        createdAt: '2026-12-21 16:35',
        resumeEligible: false,
        isDemo: true,
      },
      {
        id: 'RUN-DEMO-040',
        name: 'FinVault Wire Transfer MFA Limits',
        websiteName: 'FinVault Banking Portal (UAT)',
        suite: 'Smoke Testing',
        status: 'completed',
        passRate: 100,
        passed: 6,
        failed: 0,
        skipped: 0,
        durationMs: 94000,
        tokens: 19350,
        createdAt: '2026-12-21 11:20',
        resumeEligible: false,
        isDemo: true,
      },
      {
        id: 'RUN-DEMO-039',
        name: 'ShopStream Cart Boundary Hardening',
        websiteName: 'ShopStream Commerce (Staging)',
        suite: 'Functional',
        status: 'awaiting_approval',
        passRate: 0,
        passed: 0,
        failed: 0,
        skipped: 0,
        durationMs: 41000,
        tokens: 9420,
        createdAt: '2026-12-20 18:05',
        resumeEligible: true,
        isDemo: true,
      },
      {
        id: 'RUN-DEMO-038',
        name: 'MedCare Specialty Booking Regression',
        websiteName: 'MedCare Patient Access (QA)',
        suite: 'Full Regression',
        status: 'failed',
        passRate: 62,
        passed: 5,
        failed: 3,
        skipped: 0,
        durationMs: 142000,
        tokens: 18920,
        createdAt: '2026-12-19 14:40',
        resumeEligible: true,
        isDemo: true,
      },
    ],
    diagnostics: {
      source: 'not_checked',
      lastCheckedAt: null,
      loading: false,
      error: null,
      checks: [],
    },
    helpdesk: {
      loading: false,
      messages: [
        {
          id: 'msg-welcome',
          role: 'assistant',
          at: nowIso,
          content:
            'Welcome to **AEROTEST OPS Helpdesk**. I have context on your active run (`RUN-DEMO-041`), approval gates, failing tests, and repair proposals.\n\nTry asking:\n- Why did `TC-006` fail?\n- Why is negative test `TC-004` marked **PASSED**?\n- How do approval invalidation rules work when editing scripts?',
        },
      ],
    },
    notifications: [
      {
        id: 'notif-1',
        title: 'AI Repair Proposed Fix (REP-001)',
        message: 'Locator drift detected on TC-006 (#checkout-submit-primary). Review before/after diff in AI Repair dock.',
        level: 'amber',
        agent: 'Agent 04',
        read: false,
        timestamp: '2026-12-21T16:46:23Z',
      },
      {
        id: 'notif-2',
        title: 'BugHunter Triaged 3 Findings',
        message: '1 critical product defect (DEF-001) ready for human-confirmed Jira submission.',
        level: 'info',
        agent: 'Agent 06',
        read: false,
        timestamp: '2026-12-21T16:46:40Z',
      },
      {
        id: 'notif-3',
        title: 'Demonstration Mode Active',
        message: 'All metrics, evidence captures, and Jira actions are clearly labeled as Demonstration Data until Codex live backend is connected.',
        level: 'teal',
        agent: 'System',
        read: true,
        timestamp: '2026-12-21T16:35:00Z',
      },
    ],
  };
}
