package com.jsh.erp.service;

import com.alibaba.fastjson.JSON;
import com.alibaba.fastjson.JSONObject;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;

@Service
public class TrainingVersionService {
    @Resource
    private JdbcTemplate jdbcTemplate;

    @Value("${erp.training.version:v01}")
    private String startupVersion;

    @Value("${erp.versions.dir:/opt/erp_versions}")
    private String versionsDir;

    public JSONObject current() throws IOException {
        String version = jdbcTemplate.queryForObject(
                "SELECT COALESCE((SELECT active_version FROM erp_training_state WHERE id = 1), ?)",
                String.class, startupVersion);
        byte[] manifest = Files.readAllBytes(Paths.get(versionsDir, version, "manifest.json"));
        return JSON.parseObject(new String(manifest, StandardCharsets.UTF_8));
    }
}
