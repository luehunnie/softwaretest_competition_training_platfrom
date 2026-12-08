import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class CreditCheckRuleTest {
    @Test
    public void acceptsExactLimitAtThreeDays() {
        assertEquals(true, CreditCheckRule.canApprove(1000, 999, 1, 3));
    }

    @Test
    public void rejectsAtFourDays() {
        assertEquals(false, CreditCheckRule.canApprove(1000, 999, 1, 4));
    }

    @Test
    public void rejectsOneCentOver() {
        assertEquals(false, CreditCheckRule.canApprove(1000, 999, 2, 0));
    }

    @Test
    public void alreadyOverLimit() {
        assertEquals(false, CreditCheckRule.canApprove(1000, 1001, 1, 0));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsZeroOrder() {
        CreditCheckRule.canApprove(1000, 0, 0, 0);
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsInvalidOverdueDays() {
        CreditCheckRule.canApprove(1000, 0, 1, 366);
    }
}
