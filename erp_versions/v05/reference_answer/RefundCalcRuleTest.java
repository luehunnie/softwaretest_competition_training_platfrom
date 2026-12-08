import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class RefundCalcRuleTest {
    @Test
    public void doesNotChargeForZeroReturn() {
        assertEquals(0, RefundCalcRule.refundableCents(1000, 3, 0, 20));
    }

    @Test
    public void partialRoundDownThenCharge() {
        assertEquals(646, RefundCalcRule.refundableCents(1000, 3, 2, 20));
    }

    @Test
    public void fullReturnWaivesFee() {
        assertEquals(1000, RefundCalcRule.refundableCents(1000, 3, 3, 20));
    }

    @Test
    public void partialRefundClipped() {
        assertEquals(0, RefundCalcRule.refundableCents(1000, 3, 1, 334));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsMoreThanOrdered() {
        RefundCalcRule.refundableCents(1000, 3, 4, 0);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsFeeAbovePaidAmount() {
        RefundCalcRule.refundableCents(1000, 3, 1, 1001);
    }
}
