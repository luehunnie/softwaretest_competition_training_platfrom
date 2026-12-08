public final class ReorderRule {
    public static int reorder(int available, int dailyDemand, int leadDays, int packSize) {
        if (available < 0 || available > 50000 || dailyDemand < 1 || dailyDemand > 500
                || leadDays < 1 || leadDays > 30 || packSize < 2 || packSize > 48) {
            throw new IllegalArgumentException();
        }
        int target = dailyDemand * leadDays + (dailyDemand + 1) / 2;
        int deficit = Math.max(0, target - available);
        return (deficit + packSize - 1) / packSize * packSize;
    }
}
