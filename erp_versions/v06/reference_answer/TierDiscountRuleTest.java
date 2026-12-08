import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class TierDiscountRuleTest {
    @Test
    public void noRebateAtFirstThreshold() {
        assertEquals(0, TierDiscountRule.rebateCents(10000, true));
    }

    @Test
    public void roundsOneAndAHalfCents() {
        assertEquals(2, TierDiscountRule.rebateCents(10050, false));
    }

    @Test
    public void memberAtSecondThreshold() {
        assertEquals(800, TierDiscountRule.rebateCents(30000, true));
    }

    @Test
    public void progressiveRateAboveSecondThreshold() {
        assertEquals(604, TierDiscountRule.rebateCents(30050, false));
    }

    @Test
    public void roundsComponentsOnce() {
        assertEquals(1, TierDiscountRule.rebateCents(10013, true));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsAboveLimit() {
        TierDiscountRule.rebateCents(10000001, false);
    }
}
