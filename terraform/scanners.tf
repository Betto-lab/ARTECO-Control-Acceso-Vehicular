resource "aws_apigatewayv2_integration" "plate_scan" {
  api_id                 = aws_apigatewayv2_api.http_api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.arteco["plate_recognition"].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "plate_scan" {
  api_id               = aws_apigatewayv2_api.http_api.id
  route_key            = "POST /plate-scan"
  target               = "integrations/${aws_apigatewayv2_integration.plate_scan.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.cognito.id
  authorization_scopes = ["openid"]
}

resource "aws_lambda_permission" "plate_scan_api" {
  statement_id  = "AllowPlateScanAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.arteco["plate_recognition"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http_api.execution_arn}/*/POST/plate-scan"
}

resource "aws_apigatewayv2_integration" "face_scan" {
  api_id                 = aws_apigatewayv2_api.http_api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.arteco["face_verification"].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "face_scan" {
  api_id               = aws_apigatewayv2_api.http_api.id
  route_key            = "POST /face-scan"
  target               = "integrations/${aws_apigatewayv2_integration.face_scan.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.cognito.id
  authorization_scopes = ["openid"]
}

resource "aws_lambda_permission" "face_scan_api" {
  statement_id  = "AllowFaceScanAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.arteco["face_verification"].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http_api.execution_arn}/*/POST/face-scan"
}
