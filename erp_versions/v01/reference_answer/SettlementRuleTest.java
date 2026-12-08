import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class SettlementRuleTest {
    @Test
    public void belowThreshold() {
        assertEquals(49999, SettlementRule.amount(1, 49999, 0));
    }

    @Test
    public void atThreshold() {
        assertEquals(47500, SettlementRule.amount(1, 50000, 0));
    }

    @Test
    public void roundsHalfCentThenAppliesCoupon() {
        assertEquals(47508, SettlementRule.amount(1, 50010, 1));
    }

    @Test
    public void clipsPaymentAtZero() {
        assertEquals(0, SettlementRule.amount(1, 50000, 50000));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsZeroQuantity() {
        SettlementRule.amount(0, 100, 0);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsExcessCoupon() {
        SettlementRule.amount(2, 100, 201);
    }
}
