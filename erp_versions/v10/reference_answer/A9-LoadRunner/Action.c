#include <stdlib.h>
#include <string.h>

/* v10 工地工具结存. Controller: 14 Vusers, 14s ramp-up, 19 iterations per user.
   For the control run set the VuGen parameter scenario to control. Replay uses 1 Vuser and 3 iterations. */
Action()
{
    const char *token = getenv("ERP_TOKEN");
    const char *scenario = lr_eval_string("{scenario}");
    const char *sample = strcmp(scenario, "control") == 0 ? "V10-WARN-LOW" : "V10-WARN-SLOW";
    int request_status;
    int checks_passed;

    if (token == NULL || *token == '\0') {
        lr_error_message("Set ERP_TOKEN for the performance instance.");
        return -1;
    }

    lr_continue_on_error(1);
    lr_save_string(sample, "erp_material");
    lr_save_string("", "business_code");
    lr_save_string("", "warning_total");
    lr_save_string("", "barcode");
    lr_save_string("", "suggested_qty");
    web_reg_save_param_json("ParamName=business_code", "QueryString=$.code",
        "NotFound=warning", SEARCH_FILTERS, "Scope=Body", LAST);
    web_reg_save_param_json("ParamName=warning_total", "QueryString=$.data.total",
        "NotFound=warning", SEARCH_FILTERS, "Scope=Body", LAST);
    web_reg_save_param_json("ParamName=barcode", "QueryString=$.data.rows[0].barCode",
        "NotFound=warning", SEARCH_FILTERS, "Scope=Body", LAST);
    web_reg_save_param_json("ParamName=suggested_qty", "QueryString=$.data.rows[0].lowCritical",
        "NotFound=warning", SEARCH_FILTERS, "Scope=Body", LAST);
    web_add_header("X-Access-Token", token);

    lr_start_transaction("findStockWarningCount");
    request_status = web_url("findStockWarningCount",
        "URL=http://127.0.20.1:13000/jshERP-boot/depotItem/findStockWarningCount"
        "?currentPage=1&pageSize=10&materialParam={erp_material}&depotId=14",
        "Resource=0", "Mode=HTTP", LAST);
    checks_passed = request_status == LR_PASS
        && web_get_int_property(HTTP_INFO_RETURN_CODE) == 200
        && strcmp(lr_eval_string("{business_code}"), "200") == 0
        && strcmp(lr_eval_string("{warning_total}"), "1") == 0
        && strcmp(lr_eval_string("{barcode}"), sample) == 0
        && strtod(lr_eval_string("{suggested_qty}"), NULL) == 10.0;
    lr_end_transaction("findStockWarningCount", checks_passed ? LR_PASS : LR_FAIL);
    if (!checks_passed) {
        lr_error_message("Stock warning response did not match expectations for %s.", sample);
    }
    lr_continue_on_error(0);
    return 0;
}
