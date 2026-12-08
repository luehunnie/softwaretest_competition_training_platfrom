import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class InvoiceTaxRuleTest {
    @Test
    public void zeroRate() {
        assertEquals(0, InvoiceTaxRule.taxCents(200000000, 0));
    }

    @Test
    public void reducedRate() {
        assertEquals(14, InvoiceTaxRule.taxCents(235, 600));
    }

    @Test
    public void belowHalfCent() {
        assertEquals(6, InvoiceTaxRule.taxCents(49, 1300));
    }

    @Test
    public void halfCentRoundsUp() {
        assertEquals(7, InvoiceTaxRule.taxCents(50, 1300));
    }

    @Test
    public void largeProduct() {
        assertEquals(26000000, InvoiceTaxRule.taxCents(200000000, 1300));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsUnknownRate() {
        InvoiceTaxRule.taxCents(500, 1200);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsNegativeAmount() {
        InvoiceTaxRule.taxCents(-1, 600);
    }
}
