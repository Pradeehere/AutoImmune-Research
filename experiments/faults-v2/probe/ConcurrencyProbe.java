import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Calls one method of a shared object from many threads and compares every answer with the single-threaded one.
 * Each round uses a new object, so a race that only exists while the object is first used gets a new chance each time.
 *
 * <p>Arguments: class, method, threads, rounds, then the long values to call it with. Prints one line of JSON.
 */
public class ConcurrencyProbe {

    private static volatile Object shared;
    private static volatile int round = -1;

    private static Object fresh(Class<?> type) {
        try {
            return type.getConstructor().newInstance();
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }

    public static void main(String[] a) throws Exception {
        Class<?> type = Class.forName(a[0]);
        Method method = type.getMethod(a[1], long.class);
        int threads = Integer.parseInt(a[2]);
        int rounds = Integer.parseInt(a[3]);
        List<Long> args = new ArrayList<>();
        List<Object> expected = new ArrayList<>();
        for (int i = 4; i < a.length; i++) {
            args.add(Long.parseLong(a[i]));
            expected.add(method.invoke(type.getConstructor().newInstance(), args.get(i - 4)));
        }
        AtomicInteger wrongRounds = new AtomicInteger();
        AtomicInteger wrongAnswers = new AtomicInteger();
        AtomicInteger inRound = new AtomicInteger();
        AtomicInteger arrived = new AtomicInteger();
        AtomicReference<String> first = new AtomicReference<>();
        List<Thread> all = new ArrayList<>();
        for (int t = 0; t < threads; t++) {
            int which = t % args.size();
            Thread thread = new Thread(() -> {
                for (int r = 0; r < rounds; r++) {
                    if (arrived.incrementAndGet() == threads) {    // the last to arrive opens the round for all
                        arrived.set(0);
                        if (inRound.getAndSet(0) > 0) {
                            wrongRounds.incrementAndGet();
                        }
                        shared = fresh(type);
                        round = r;
                    } else {
                        while (round < r) {                        // spinning, so that all start within nanoseconds
                            Thread.onSpinWait();
                        }
                    }
                    Object got;
                    try {
                        got = method.invoke(shared, args.get(which));
                    } catch (InvocationTargetException e) {
                        got = e.getCause().getClass().getName();
                    } catch (IllegalAccessException e) {
                        throw new IllegalStateException(e);
                    }
                    if (!Objects.equals(got, expected.get(which))) {
                        inRound.incrementAndGet();
                        wrongAnswers.incrementAndGet();
                        first.compareAndSet(null, a[1] + "(" + args.get(which) + ") returned " + got);
                    }
                }
            });
            thread.setUncaughtExceptionHandler((who, e) -> {
                e.printStackTrace();
                System.exit(3);                                    // the others would wait for this thread forever
            });
            all.add(thread);
            thread.start();
        }
        for (Thread thread : all) {
            thread.join();
        }
        if (inRound.get() > 0) {
            wrongRounds.incrementAndGet();
        }
        String example = first.get() == null ? "null"
                : "\"" + first.get().replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
        System.out.println("{\"probe\":\"concurrency-v1\",\"calls\":" + (long) rounds * threads + ",\"rounds\":" + rounds
                + ",\"wrong_rounds\":" + wrongRounds + ",\"wrong_answers\":" + wrongAnswers + ",\"example\":" + example + "}");
        System.exit(0);
    }
}
