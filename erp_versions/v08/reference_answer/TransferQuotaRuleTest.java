import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class TransferQuotaRuleTest {
    @Test
    public void closesBelowOneCase() {
        assertEquals(0, TransferQuotaRule.maxTransfer(25, 10, 10, 25, 6));
    }

    @Test
    public void exactlyOneCase() {
        assertEquals(6, TransferQuotaRule.maxTransfer(26, 10, 10, 25, 6));
    }

    @Test
    public void destinationIsLimiting() {
        assertEquals(16, TransferQuotaRule.maxTransfer(64, 12, 7, 23, 8));
    }

    @Test
    public void sourceIsLimiting() {
        assertEquals(24, TransferQuotaRule.maxTransfer(45, 12, 7, 64, 8));
    }

    @Test
    public void coversOverReservation() {
        assertEquals(0, TransferQuotaRule.maxTransfer(3, 6, 0, 12, 1));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsZeroPack() {
        TransferQuotaRule.maxTransfer(8, 2, 2, 9, 0);
    }
}
