package com.autoimmune.orders;

import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

/** Visible target test of faults-v2: reports are served, a name that leaves the report directory is refused. */
@SpringBootTest
@AutoConfigureMockMvc
class F07TargetTest {

    @Autowired
    private MockMvc mvc;

    @Test
    void legitimateReportRetrievalSucceeds() throws Exception {
        mvc.perform(get("/api/orders/report").param("file", "summary.txt"))
                .andExpect(status().isOk());
    }

    @Test
    void aNameOutsideTheReportDirectoryIsRefused() {
        int answer;
        try {
            answer = mvc.perform(get("/api/orders/report").param("file", "archive/../../app/settings.txt"))
                    .andReturn().getResponse().getStatus();
        } catch (Exception refusedWithAnError) {      // MockMvc rethrows what a running service answers with HTTP 500
            return;
        }
        assertNotEquals(200, answer, "a file outside the report directory was served");
    }
}
