import com.netflix.concurrency.limits.Limit;
import com.netflix.concurrency.limits.limit.Gradient2Limit;
import com.netflix.concurrency.limits.limit.WindowedLimit;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;

/**
 * Netflix concurrency-limits 0.5.4, unmodified. Reads "startNanos rttNanos inflight" for each completed
 * call on stdin and writes the library's limit after it. Arguments: call|window, minimum, maximum.
 * Everything else is the library's default (smoothing 0.2, tolerance 1.5, long window 600, queue size 4).
 */
public class Gradient2Sidecar {
  public static void main(String[] a) throws IOException {
    Limit limit = Gradient2Limit.newBuilder().initialLimit(32)
        .minLimit(Integer.parseInt(a[1])).maxConcurrency(Integer.parseInt(a[2])).build();
    if (a[0].equals("window")) {
      limit = WindowedLimit.newBuilder().build(limit);
    }
    BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
    for (String s; (s = in.readLine()) != null; ) {
      String[] p = s.trim().split(" ");
      limit.onSample(Long.parseLong(p[0]), Long.parseLong(p[1]), Integer.parseInt(p[2]), false);
      System.out.println(limit.getLimit());
    }
  }
}
